import torch
import torch.nn as nn
import torch.optim as optim
import numpy as np
import pandas as pd
from transformers import BertModel, BertTokenizer
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
from tasks.vae.vae import VariationalAutoencoderMissingValues, check_category_dimensions
import os.path
from torch.utils.data import TensorDataset, DataLoader


# + tags=["parameters"]
upstream = ["vae_prepare"]  # Add upstream dependencies if needed
product = None
nepoch = None
batch_size = None
reuse_model = None
# -

best_val_loss = float('inf')
model_path = product["model"]
numeric_file = upstream["vae_prepare"]["numeric_file"]
categorical_file = upstream["vae_prepare"]["categorical_file"]
text_file = upstream["vae_prepare"]["text_file"]

if numeric_file is None and categorical_file is None and text_file is None:
    # Simulated Mixed Tabular Data (Replace with real dataset)
    np.random.seed(42)
    nrecords = 1000
    num_features = np.random.rand(nrecords, 3).astype(np.float32)  # 3 numerical
    cat_features = np.random.randint(0, 5, (nrecords, 2))  # 2 categorical (5 classes each)
    text_features = ["example sentence " + str(i) for i in range(nrecords)]  # Simulated text

    # Introduce Missing Values
    num_features[np.random.rand(*num_features.shape) < 0.2] = np.nan
    cat_features[np.random.rand(*cat_features.shape) < 0.2] = -1  # Categorical missing as -1
    text_features = ["" if np.random.rand() < 0.2 else text for text in text_features]  # Missing text as ""

    num_tensor = torch.tensor(num_features)
    cat_tensor = torch.tensor(cat_features, dtype=torch.long)
else:
    # Load data from files
    numeric_df = pd.read_csv(numeric_file)
    categorical_df = pd.read_csv(categorical_file)
    print(categorical_df.nunique())
    # Unique values and their frequencies
    print({col: categorical_df[col].value_counts().to_dict() for col in categorical_df.columns})


    text_df = pd.read_csv(text_file)

    for col in categorical_df.columns:
        unique_values = categorical_df[col].unique()
        num_unique = len(unique_values)
        print(f"\nColumn '{col}': {unique_values}")
        print(f"  Number of unique values: {num_unique}")    

    # Handle missing values (replace with NaN)
    numeric_df = numeric_df.replace([-np.inf, np.inf], np.nan)
    categorical_df = categorical_df.replace([-np.inf, np.inf], np.nan)
    # Unique values count per column
    print(categorical_df.nunique())
    # Unique values and their frequencies
    print({col: categorical_df[col].value_counts().to_dict() for col in categorical_df.columns})

    # Standardize numerical data
    scaler = StandardScaler()
    numeric_scaled = scaler.fit_transform(numeric_df.values)
    num_tensor = torch.tensor(numeric_scaled, dtype=torch.float32)

    # Handle categorical data (replace NaN with -1)
    cat_features = categorical_df.fillna(-1).values
    cat_tensor = torch.tensor(cat_features, dtype=torch.long)
    check_category_dimensions(cat_tensor, "full")

    # Handle text data
    text_features = text_df['text'].tolist()  # Assuming your text column is named 'text'


combined_cat_labels = categorical_df.astype(str).apply(lambda x: '_'.join(x), axis=1).values

# Load BERT Tokenizer
tokenizer = BertTokenizer.from_pretrained("bert-base-uncased")

# Tokenize Text Features
text_tokens = tokenizer(text_features, padding=True, truncation=True, return_tensors="pt")
text_input_ids = text_tokens["input_ids"]
text_attention_mask = text_tokens["attention_mask"]

# Convert to Tensors

text_tensor = text_input_ids
text_mask = (text_tensor == 0)

# Replace NaNs/Missing Values with Default !!!!!!
#num_tensor[torch.isnan(num_tensor)] = 0
#cat_tensor[cat_tensor == -1] = 0
# Create numerical mask (1 for present, 0 for NaN)
num_mask = (~torch.isnan(num_tensor)).float()
# Replace NaNs in numerical tensor with 0
num_tensor = torch.nan_to_num(num_tensor, nan=0.0)

# Create categorical mask (1 for present, 0 for -1)
cat_mask = (cat_tensor != -1).float()

# Get BERT embeddings
bert_model = BertModel.from_pretrained("bert-base-uncased")
with torch.no_grad():
    bert_embeddings = bert_model(text_input_ids, attention_mask=text_attention_mask).pooler_output

# Split data into training and validation sets
num_train, num_val, cat_train, cat_val, text_train, text_val, bert_train, bert_val, num_mask_train, num_mask_val, cat_mask_train, cat_mask_val, text_mask_train, text_mask_val = train_test_split(
    num_tensor, cat_tensor, text_input_ids, bert_embeddings, num_mask, cat_mask, text_mask, test_size=0.2, random_state=42,
    stratify=combined_cat_labels
)

# Determine categorical dimensions from the training data
cat_dims = [len(torch.unique(cat_train[:, i])) for i in range(cat_train.shape[1])]

# Create TensorDatasets
# Create TensorDatasets
train_dataset = TensorDataset(num_train, cat_train, text_train, num_mask_train, cat_mask_train, text_mask_train, bert_train)
val_dataset = TensorDataset(num_val, cat_val, text_val, num_mask_val, cat_mask_val, text_mask_val, bert_train)

check_category_dimensions(cat_train, "Training")
check_category_dimensions(cat_val, "Validation")

# Create DataLoaders
train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True, drop_last=True)
val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False, drop_last=True)


def vae_loss(num_recon, cat_recon, text_recon, num_target, cat_target, text_target, num_mask, cat_mask, text_mask, mu, logvar, beta=0.1):
    # Numerical reconstruction loss (MSE)
    num_recon_loss = nn.MSELoss(reduction='sum')(num_recon * num_mask, num_target * num_mask) / num_mask.sum()

    # Categorical reconstruction loss (CrossEntropy)
    cat_recon_reshaped = cat_recon.view(-1, sum(model.cat_dims))
    cat_target_masked = cat_target * cat_mask.long()  # Apply mask to target
    cat_losses = []
    start_idx = 0
    for i, dim in enumerate(model.cat_dims):
        end_idx = start_idx + dim
        # Use integer division here to get the correct column index in cat_tensor
        cat_loss = nn.CrossEntropyLoss()(cat_recon_reshaped[:, start_idx:end_idx], cat_target_masked[:, i])
        cat_losses.append(cat_loss)
        start_idx = end_idx
    cat_recon_loss = torch.mean(torch.stack(cat_losses))
    

    # Text reconstruction loss (MSE) - using bert_embeddings as target
    text_recon_loss = nn.MSELoss(reduction='sum')(text_recon * text_mask.unsqueeze(-1), text_target * text_mask.unsqueeze(-1)) / text_mask.sum()

    # KL Divergence loss
    kl_loss = -0.5 * torch.mean(1 + logvar - mu.pow(2) - logvar.exp())

    # Total loss: Reconstruction loss + KL divergence (with beta to control weight of KL)
    recon_loss = num_recon_loss + cat_recon_loss + text_recon_loss
    total_loss = recon_loss + beta * kl_loss

    return total_loss

# Model Setup
print(torch.version.cuda)

print(torch.cuda.is_available())

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
cat_dims = [len(np.unique(cat_train[:, i].numpy())) for i in range(cat_train.shape[1])]
print(cat_dims)

model = VariationalAutoencoderMissingValues(num_dim=num_train.shape[1], cat_dims=cat_dims).to(device) # Use the new class
optimizer = optim.Adam(model.parameters(), lr=0.001)


# Check if model file exists and load it
model_path = product["model"]
if reuse_model and os.path.exists(model_path):
    print(f"Loading model from {model_path}")
    checkpoint = torch.load(model_path, map_location=device)
    model.load_state_dict(torch.load(model_path, map_location=device)) # load the model state dict
    start_epoch = 0
    print ("Model loaded without optimizer or epoch data.")
else:
    print("Starting training from scratch.")
    start_epoch = 0

# Move Data to Device
num_train, cat_train, text_train, num_mask_train, cat_mask_train, text_mask_train, bert_train = num_train.to(device), cat_train.to(device), text_train.to(device), num_mask_train.to(device), cat_mask_train.to(device), text_mask_train.to(device), bert_train.to(device)
num_val, cat_val, text_val, num_mask_val, cat_mask_val, text_mask_val, bert_val = num_val.to(device), cat_val.to(device), text_val.to(device), num_mask_val.to(device), cat_mask_val.to(device), text_mask_val.to(device), bert_val.to(device)

# Training Loop
# Training and Validation Loop
for epoch in range(nepoch):
    model.train()  # Set model to training mode
    total_train_loss = 0
    for batch_idx, (num_batch, cat_batch, text_batch, num_mask_batch, cat_mask_batch, text_mask_batch, bert_batch) in enumerate(train_loader): # Unpack masks
        num_batch = num_batch.to(device)
        cat_batch = cat_batch.to(device)
        text_batch = text_batch.to(device)
        bert_batch = bert_batch.to(device)
        num_mask_batch = num_mask_batch.to(device)  # Move masks to device
        cat_mask_batch = cat_mask_batch.to(device)
        text_mask_batch = text_mask_batch.to(device)

        optimizer.zero_grad()
        num_recon_train, cat_recon_train, text_recon_train, mu_train, logvar_train = model(
            num_batch, cat_batch, text_batch, num_mask_batch, cat_mask_batch, text_mask_batch
        )
        loss_train = vae_loss(
            num_recon_train, cat_recon_train, text_recon_train, num_batch, cat_batch, bert_batch,
            num_mask_batch, cat_mask_batch, text_mask_batch, mu_train, logvar_train
        )
        loss_train.backward()
        optimizer.step()

        total_train_loss += loss_train.item()
        if batch_idx % 100 == 0:
            print(f"Epoch [{epoch}/{nepoch}], Batch [{batch_idx}/{len(train_loader)}], Train Loss: {loss_train.item():.4f}")

    avg_train_loss = total_train_loss / len(train_loader)

    model.eval()  # Set model to evaluation mode
    total_val_loss = 0
    with torch.no_grad():
        for num_batch_val, cat_batch_val, text_batch_val, num_mask_val, cat_mask_val, text_mask_val, bert_batch_val in val_loader: # Unpack masks
            num_batch_val = num_batch_val.to(device)
            cat_batch_val = cat_batch_val.to(device)
            text_batch_val = text_batch_val.to(device)
            bert_batch_val = bert_batch_val.to(device)
            num_mask_val = num_mask_val.to(device)
            cat_mask_val = cat_mask_val.to(device)
            text_mask_val = text_mask_val.to(device)

            num_recon_val, cat_recon_val, text_recon_val, mu_val, logvar_val = model(
                num_batch_val, cat_batch_val, text_batch_val, num_mask_val, cat_mask_val, text_mask_val
            )
            loss_val = vae_loss(
                num_recon_val, cat_recon_val, text_recon_val, num_batch_val, cat_batch_val, bert_batch_val,
                num_mask_val, cat_mask_val, text_mask_val, mu_val, logvar_val
            )
            total_val_loss += loss_val.item()

        avg_val_loss = total_val_loss / len(val_loader)
        print(f"Epoch [{epoch}/{nepoch}], Avg Train Loss: {avg_train_loss:.4f}, Avg Val Loss: {avg_val_loss:.4f}")

    # Save the best model based on validation loss
    if avg_val_loss < best_val_loss:
        best_val_loss = avg_val_loss
        torch.save(model.state_dict(), model_path.replace(".pth", "_best.pth"))  # Save with a "_best" suffix
        print(f"✨ Best model saved at epoch {epoch + 1} with Val Loss: {best_val_loss:.4f}")


# Save the Model
torch.save(model.state_dict(), product["model"])
print("✅ Model weights saved!")

# Generate New Data from Latent Space
z_sample = torch.randn((5, 16)).to(device)
num_generated = model.num_decoder(z_sample).detach().cpu().numpy()
cat_generated = model.cat_decoder(z_sample).detach().cpu().numpy()
text_generated = model.text_decoder(z_sample).detach().cpu().numpy()

print("Generated Numerical Data Sample:\n", num_generated)
print("Generated Categorical Data Sample:\n", cat_generated)
print("Generated Text Data Sample:\n", text_generated)