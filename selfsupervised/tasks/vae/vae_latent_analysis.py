# latent_space_analysis.py

import torch
import numpy as np
import pandas as pd
from transformers import BertModel, BertTokenizer
from sklearn.preprocessing import StandardScaler
import umap
import matplotlib.pyplot as plt
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import accuracy_score, mean_squared_error, r2_score
from tasks.vae.vae import VariationalAutoencoder, check_category_dimensions

# + tags=["parameters"]
upstream = ["selfsupervised","vae_prepare"]  # Add upstream dependencies if needed
product = None
label = None
classifier = None
umap = None
# -


def save_embeddings_csv(latent_space, labels=None, filename="embeddings.csv"):
    """Saves the latent space embeddings to a CSV file."""
    df = pd.DataFrame(latent_space)
    if labels is not None:
        df["label"] = labels
    df.to_csv(filename, index=False)
    print(f"Embeddings saved to {filename}")

def load_embeddings_csv(filename="embeddings.csv"):
    """Loads the latent space embeddings from a CSV file."""
    df = pd.read_csv(filename)
    labels = df.pop("label") if "label" in df else None
    return df.values, labels.values if labels is not None else None

def load_latent_space(model_path, numeric_df, categorical_df, text_df, device):
    """Loads a trained VAE model and returns the latent space."""
    numeric_df = numeric_df.replace([-np.inf, np.inf], np.nan)
    categorical_df = categorical_df.replace([-np.inf, np.inf], np.nan)
    
    scaler = StandardScaler()
    numeric_scaled = scaler.fit_transform(numeric_df.values)
    num_tensor = torch.tensor(numeric_scaled, dtype=torch.float32).to(device)
    cat_features = categorical_df.fillna(-1).values
    cat_tensor = torch.tensor(cat_features, dtype=torch.long).to(device)
    check_category_dimensions(cat_tensor, "full")


    text_features = text_df['text'].tolist()
    tokenizer = BertTokenizer.from_pretrained("bert-base-uncased")
    text_tokens = tokenizer(text_features, padding=True, truncation=True, return_tensors="pt")
    text_input_ids = text_tokens["input_ids"].to(device)
    text_attention_mask = text_tokens["attention_mask"].to(device)
    bert_model = BertModel.from_pretrained("bert-base-uncased").to(device)
    with torch.no_grad():
        bert_embeddings = bert_model(text_input_ids, attention_mask=text_attention_mask).pooler_output.to(device)

    cat_dims = [len(torch.unique(cat_tensor[:, i])) for i in range(cat_tensor.shape[1])]    
    
    print(cat_dims)
    model = VariationalAutoencoder(num_dim=num_tensor.shape[1], cat_dims=cat_dims).to(device)
    model.load_state_dict(torch.load(model_path, map_location=device))
    model.eval()

    with torch.no_grad():
        _, _, _, mu, _ = model(num_tensor, cat_tensor, text_input_ids)

    return mu.cpu().numpy()

def visualize_latent_space(latent_space, labels=None):
    print("Visualizes the latent space using UMAP.")
    reducer = umap.UMAP()
    embedding = reducer.fit_transform(latent_space)
    plt.figure(figsize=(10, 8))
    if labels is not None:
        plt.scatter(embedding[:, 0], embedding[:, 1], c=labels, cmap='Spectral', s=5)
        plt.colorbar(label='Labels')
    else:
        plt.scatter(embedding[:, 0], embedding[:, 1], s=5)
    plt.title('UMAP of Latent Space')
    plt.xlabel('UMAP Dimension 1')
    plt.ylabel('UMAP Dimension 2')
    plt.show()
    return embedding

def build_classifier_model(latent_space, labels_file):
    """Builds a supervised classification model using the latent space."""
    labels_df = pd.read_csv(labels_file)
    labels = labels_df[label].values  # Assuming your label column is named 'label'

    X_train, X_test, y_train, y_test = train_test_split(latent_space, labels, test_size=0.2, random_state=42)
    print(X_train)
    model = RandomForestClassifier()
    model.fit(X_train, y_train)
    predictions = model.predict(X_test)
    accuracy = accuracy_score(y_test, predictions)
    print(f"Supervised Model Accuracy: {accuracy}")
    return model, predictions, accuracy


def build_regressor_model(latent_space, labels_file):
    """Builds a supervised classification model using the latent space."""
    labels_df = pd.read_csv(labels_file)
    labels = labels_df[label].values  # Assuming your label column is named 'label'

    X_train, X_test, y_train, y_test = train_test_split(latent_space, labels, test_size=0.2, random_state=42)
    print(X_train)
    model = RandomForestRegressor()
    model.fit(X_train, y_train)
    predictions = model.predict(X_test)
    mse = mean_squared_error(y_test, predictions)
    r2 = r2_score(y_test, predictions)

    print("Supervised Regression Model Performance:")
    print(f"Mean Squared Error (MSE): {mse:.4f}")
    print(f"R-squared (R2): {r2:.4f}")

    return model, mse, r2


numeric_file = upstream["vae_prepare"]["numeric_file"]
categorical_file = upstream["vae_prepare"]["categorical_file"]
text_file = upstream["vae_prepare"]["text_file"]
labels_file = upstream["vae_prepare"]["labels_file"]


numeric_df = pd.read_csv(numeric_file)
numeric_df.head()

categorical_df = pd.read_csv(categorical_file)
print(categorical_df.nunique())
# Unique values and their frequencies
print({col: categorical_df[col].value_counts().to_dict() for col in categorical_df.columns})

print(f"Successfully loaded: {categorical_file}")
print("\nFirst 5 rows of the DataFrame:")
print(categorical_df.head())

print("\nInformation about the DataFrame:")
categorical_df.info()
print("\nNumber of unique values in each column:")
for col in categorical_df.columns:
    unique_values = categorical_df[col].unique()
    num_unique = len(unique_values)
    print(f"\nColumn '{col}': {unique_values}")
    print(f"  Number of unique values: {num_unique}")
text_df = pd.read_csv(text_file)
text_df.head()


np.random.seed(42)

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

latent_space = load_latent_space(upstream["selfsupervised"]["model"],
                                 numeric_df, categorical_df, text_df, device)

df = pd.DataFrame(latent_space)
df.to_csv(product["latent"], index=False)

if umap:
    labels = pd.read_csv(labels_file)['label'].values
    embedding = visualize_latent_space(latent_space, labels=labels)
    save_embeddings_csv(latent_space, labels, product["umap"])

if classifier:
    _model, predictions, accuracy = build_classifier_model(latent_space, labels_file)    
    print(accuracy)
else: 
    _model, mse, r2 = build_regressor_model(latent_space, labels_file)
    print(mse, r2)