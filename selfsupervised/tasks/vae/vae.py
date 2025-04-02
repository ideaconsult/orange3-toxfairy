import torch
import torch.nn as nn
from transformers import BertModel


def check_category_dimensions(cat_tensor, dataset_name=""):
    """Checks and prints the number of unique categories in each column of a categorical tensor."""
    if cat_tensor is not None and cat_tensor.numel() > 0:
        num_categorical_features = cat_tensor.shape[1]
        print(f"\nCategory Dimensions for {dataset_name} set:")
        for i in range(num_categorical_features):
            unique_categories = torch.unique(cat_tensor[:, i])
            num_unique = len(unique_categories)
            print(f"  Feature {i}: {num_unique} unique categories (Examples: {unique_categories[:5].tolist() if num_unique > 0 else []})")
    else:
        print(f"\n{dataset_name} categorical data is empty or None.")


# Variational Autoencoder with BERT for Text and Masking
class VariationalAutoencoder(nn.Module):
    def __init__(self, num_dim, cat_dims, bert_model="bert-base-uncased", latent_dim=16):
        super().__init__()

        self.num_dim = num_dim
        self.cat_dims = cat_dims
        self.latent_dim = latent_dim
        self.bert = BertModel.from_pretrained(bert_model)

        # Numerical Encoder
        self.num_encoder = nn.Sequential(
            nn.Linear(num_dim * 2, 64),  # Input: numerical + mask
            nn.ReLU(),
            nn.Linear(64, 32),
            nn.ReLU()
        )

        # Categorical Features (Embeddings) and Encoder
        self.cat_embeddings = nn.ModuleList([nn.Embedding(cat_dim + 1, 8, padding_idx=0) for cat_dim in cat_dims]) # +1 for -1, padding_idx for masking
        self.cat_encoder = nn.Sequential(
            nn.Linear(len(cat_dims) * 8 * 2, 64),  # Input: embeddings + mask
            nn.ReLU(),
            nn.Linear(64, 32),
            nn.ReLU()
        )

        # BERT for Text Features
        self.text_encoder = nn.Linear(768 * 2, 64)  # Input: BERT embedding + mask
        self.text_encoder_final = nn.Linear(64, 32) # Further reduction

        # Latent Space for VAE
        self.fc_mu = nn.Linear(32 * 3, latent_dim)  # Mean (numerical, categorical, text)
        self.fc_logvar = nn.Linear(32 * 3, latent_dim)  # Log variance

        # Separate Decoder Networks for Each Feature Type
        # Decoder for Numerical Features
        self.num_decoder = nn.Sequential(
            nn.Linear(latent_dim, 32),
            nn.ReLU(),
            nn.Linear(32, num_dim)
        )

        # Decoder for Categorical Features
        self.cat_decoder = nn.Sequential(
            nn.Linear(latent_dim, 32),
            nn.ReLU(),
            nn.Linear(32, sum(cat_dims))
        )

        # Decoder for Text Features (BERT output)
        self.text_decoder = nn.Sequential(
            nn.Linear(latent_dim, 32),
            nn.ReLU(),
            nn.Linear(32, 768)
        )

    def reparameterize(self, mu, logvar):
        std = torch.exp(0.5 * logvar)
        eps = torch.randn_like(std)
        return mu + eps * std

    def encode_numerical(self, x, mask):
        combined = torch.cat([x, mask], dim=1)
        return self.num_encoder(combined)

    def encode_categorical(self, x, mask):
        embeddings = [emb(x[:, i]) for i, emb in enumerate(self.cat_embeddings)]
        masked_embeddings = [embeddings[i] * mask[:, i].unsqueeze(-1) for i in range(len(embeddings))]
        combined = torch.cat(masked_embeddings + [mask.unsqueeze(-1)], dim=1).flatten(start_dim=1)
        return self.cat_encoder(combined)

    def encode_text(self, x, mask):
        text_emb = self.bert(x, attention_mask=(x != 0)).pooler_output
        masked_emb = torch.cat([text_emb, mask.unsqueeze(-1)], dim=1)
        hidden = self.text_encoder(masked_emb)
        return self.text_encoder_final(hidden)

    def forward(self, num_x, cat_x, text_x, num_mask, cat_mask, text_mask):
        # Encode Features
        num_enc = self.encode_numerical(num_x, num_mask)
        cat_enc = self.encode_categorical(cat_x, cat_mask)
        text_enc = self.encode_text(text_x, text_mask)

        # Concatenate Encodings & Map to Latent Space
        fused = torch.cat([num_enc, cat_enc, text_enc], dim=1)
        mu, logvar = self.fc_mu(fused), self.fc_logvar(fused)
        z = self.reparameterize(mu, logvar)

        # Separate Decoding for Each Feature Type
        num_recon = self.num_decoder(z)
        cat_recon = self.cat_decoder(z)
        text_recon = self.text_decoder(z)

        return num_recon, cat_recon, text_recon, mu, logvar
    
# Define the VariationalAutoencoderMissingValues class
class VariationalAutoencoderMissingValues(nn.Module):
    def __init__(self, num_dim, cat_dims, bert_model="bert-base-uncased", latent_dim=16):
        super().__init__()

        self.num_dim = num_dim
        self.cat_dims = cat_dims
        self.latent_dim = latent_dim
        self.bert = BertModel.from_pretrained(bert_model)

        # Numerical Encoder
        self.num_encoder = nn.Sequential(
            nn.Linear(num_dim * 2, 64),  # Input: numerical + mask
            nn.ReLU(),
            nn.Linear(64, 32),
            nn.ReLU()
        )

        # Categorical Features (Embeddings) and Encoder
        self.cat_embeddings = nn.ModuleList([nn.Embedding(cat_dim + 1, 8, padding_idx=0) for cat_dim in cat_dims]) # +1 for -1, padding_idx for masking
        self.cat_encoder = nn.Sequential(
            nn.Linear(len(cat_dims) * 8 * 2, 64),  # Input: embeddings + mask
            nn.ReLU(),
            nn.Linear(64, 32),
            nn.ReLU()
        )

        # BERT for Text Features
        self.text_encoder = nn.Linear(768 * 2, 64)  # Input: BERT embedding + mask
        self.text_encoder_final = nn.Linear(64, 32) # Further reduction

        # Latent Space for VAE
        self.fc_mu = nn.Linear(32 * 3, latent_dim)  # Mean (numerical, categorical, text)
        self.fc_logvar = nn.Linear(32 * 3, latent_dim)  # Log variance

        # Separate Decoder Networks for Each Feature Type
        # Decoder for Numerical Features
        self.num_decoder = nn.Sequential(
            nn.Linear(latent_dim, 32),
            nn.ReLU(),
            nn.Linear(32, num_dim)
        )

        # Decoder for Categorical Features
        self.cat_decoder = nn.Sequential(
            nn.Linear(latent_dim, 32),
            nn.ReLU(),
            nn.Linear(32, sum(cat_dims))
        )

        # Decoder for Text Features (BERT output)
        self.text_decoder = nn.Sequential(
            nn.Linear(latent_dim, 32),
            nn.ReLU(),
            nn.Linear(32, 768)
        )

    def reparameterize(self, mu, logvar):
        std = torch.exp(0.5 * logvar)
        eps = torch.randn_like(std)
        return mu + eps * std

    def encode_numerical(self, x, mask):
        combined = torch.cat([x, mask], dim=1)
        return self.num_encoder(combined)

    def encode_categorical(self, x, mask):
        embeddings = [emb(x[:, i]) for i, emb in enumerate(self.cat_embeddings)]
        masked_embeddings = [embeddings[i] * mask[:, i].unsqueeze(-1) for i in range(len(embeddings))]
        combined = torch.cat(masked_embeddings + [mask.unsqueeze(-1)], dim=1).flatten(start_dim=1)
        return self.cat_encoder(combined)

    def encode_text(self, x, mask):
        text_emb = self.bert(x, attention_mask=(x != 0)).pooler_output
        masked_emb = torch.cat([text_emb, mask.unsqueeze(-1)], dim=1)
        hidden = self.text_encoder(masked_emb)
        return self.text_encoder_final(hidden)

    def forward(self, num_x, cat_x, text_x, num_mask, cat_mask, text_mask):
        # Encode Features
        num_enc = self.encode_numerical(num_x, num_mask)
        cat_enc = self.encode_categorical(cat_x, cat_mask)
        text_enc = self.encode_text(text_x, text_mask)

        # Concatenate Encodings & Map to Latent Space
        fused = torch.cat([num_enc, cat_enc, text_enc], dim=1)
        mu, logvar = self.fc_mu(fused), self.fc_logvar(fused)
        z = self.reparameterize(mu, logvar)

        # Separate Decoding for Each Feature Type
        num_recon = self.num_decoder(z)
        cat_recon = self.cat_decoder(z)
        text_recon = self.text_decoder(z)

        return num_recon, cat_recon, text_recon, mu, logvar