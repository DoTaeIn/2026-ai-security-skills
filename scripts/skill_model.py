import torch
from torch import nn

def attention_pool(score_layer, x, mask):
    scores = score_layer(x).squeeze(-1).masked_fill(~mask, float("-inf"))
    weights = scores.softmax(dim=-1)
    return (x * weights.unsqueeze(-1)).sum(dim=-2), weights

def score_layer():
    return nn.Sequential(nn.Linear(128, 64), nn.Tanh(), nn.Linear(64, 1))

class SkillClassifier(nn.Module):
    def __init__(self):
        super().__init__()
        self.projection = nn.Linear(300, 128, bias=False)
        self.position = nn.Embedding(512, 128)
        layer = nn.TransformerEncoderLayer(
            128, 4, dim_feedforward=512, dropout=0.1, batch_first=True)
        self.encoder = nn.TransformerEncoder(layer, 2, enable_nested_tensor=False)
        for block in self.encoder.layers:
            for p in block.parameters():
                if p.ndim > 1:
                    nn.init.xavier_uniform_(p)
        self.token_score = score_layer()
        self.chunk_score = score_layer()  # 토큰 pooling과 다른 가중치
        self.head = nn.Linear(128, 1)

    def forward(self, embeddings, token_mask):
        # 문서 하나: [청크 수, 512, 300], [청크 수, 512]
        if embeddings.ndim != 3 or len(embeddings) == 0 or embeddings.shape[1:] != (512, 300):
            raise ValueError("입력은 [청크 수, 512, 300]이어야 합니다.")
        if token_mask.shape != embeddings.shape[:2] or not token_mask.any(dim=1).all():
            raise ValueError("각 청크에 실제 토큰이 필요합니다.")
        positions = torch.arange(512, device=embeddings.device)
        x = self.projection(embeddings) + self.position(positions)
        x = x * token_mask.unsqueeze(-1)
        encoded = self.encoder(x, src_key_padding_mask=~token_mask)
        chunks, token_weights = attention_pool(self.token_score, encoded, token_mask)
        chunk_mask = torch.ones(len(chunks), dtype=torch.bool, device=chunks.device)
        document, chunk_weights = attention_pool(self.chunk_score, chunks, chunk_mask)
        logit = self.head(document).squeeze(-1)
        return logit, document, chunk_weights

