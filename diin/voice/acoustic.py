"""Convolutional phoneme-to-mel model used only for training and ONNX export.

Runtime loads the exported graphs with onnxruntime and does not import torch.
"""

from __future__ import annotations

import math

import torch
import torch.nn.functional as F
from torch import nn

from diin.voice.melspec import N_MEL


class _Block(nn.Module):
    def __init__(self, channels: int, dilation: int):
        super().__init__()
        self.first = nn.Conv1d(channels, channels, 3, padding=dilation, dilation=dilation)
        self.second = nn.Conv1d(channels, channels, 3, padding=1)
        # Per-frame LayerNorm. GroupNorm over time made short crops and full
        # sentences disagree, so durations collapsed at inference.
        self.norm_first = nn.LayerNorm(channels)
        self.norm_second = nn.LayerNorm(channels)

    def forward(self, hidden: torch.Tensor) -> torch.Tensor:
        # hidden is (batch, channels, time)
        residual = self.first(hidden).transpose(1, 2)
        residual = F.gelu(self.norm_first(residual)).transpose(1, 2)
        residual = self.norm_second(self.second(residual).transpose(1, 2)).transpose(1, 2)
        return hidden + residual


class _Stack(nn.Module):
    def __init__(self, channels: int, blocks: int):
        super().__init__()
        dilations = [1, 2, 4, 8, 1, 2, 4, 8]
        self.blocks = nn.ModuleList(
            _Block(channels, dilations[index % len(dilations)]) for index in range(blocks)
        )

    def forward(self, hidden: torch.Tensor) -> torch.Tensor:
        # hidden is (batch, time, channels)
        value = hidden.transpose(1, 2)
        for block in self.blocks:
            value = block(value)
        return value.transpose(1, 2)


class AcousticModel(nn.Module):
    def __init__(self, n_symbols: int, channels: int = 256, blocks: int = 6, n_mel: int = N_MEL):
        super().__init__()
        self.channels = channels
        self.n_mel = n_mel
        self.embedding = nn.Embedding(n_symbols, channels, padding_idx=0)
        self.encoder = _Stack(channels, blocks)
        self.duration = nn.Sequential(
            nn.Conv1d(channels, channels, 3, padding=1),
            nn.ReLU(),
            nn.Conv1d(channels, channels, 3, padding=1),
            nn.ReLU(),
            nn.Conv1d(channels, 1, 1),
        )
        self.decoder = _Stack(channels, blocks)
        self.mel_head = nn.Linear(channels, n_mel)
        self.postnet = nn.Sequential(
            nn.Conv1d(n_mel, channels, 5, padding=2),
            nn.ReLU(),
            nn.Conv1d(channels, n_mel, 5, padding=2),
        )
        # log(6) so the first guesses are several frames, not one.
        nn.init.zeros_(self.duration[-1].weight)
        nn.init.constant_(self.duration[-1].bias, 1.8)

    def _positional(self, frames: int, device, dtype) -> torch.Tensor:
        half = self.channels // 2
        position = torch.arange(frames, device=device, dtype=dtype).unsqueeze(1)
        div = torch.exp(torch.arange(half, device=device, dtype=dtype) * (-math.log(10000.0) / self.channels))
        angles = position * div.unsqueeze(0)
        return torch.cat((angles.sin(), angles.cos()), dim=1).unsqueeze(0)

    def encode(self, ids: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        hidden = self.encoder(self.embedding(ids))
        log_duration = self.duration(hidden.transpose(1, 2)).squeeze(1)
        return hidden, log_duration

    def decode(self, hidden: torch.Tensor) -> torch.Tensor:
        # A repeated phoneme vector is constant inside the phone. Frame position
        # lets the decoder change the spectrum across those frames.
        hidden = hidden + self._positional(hidden.shape[1], hidden.device, hidden.dtype)
        decoded = self.decoder(hidden)
        mel = self.mel_head(decoded)
        residual = self.postnet(mel.transpose(1, 2)).transpose(1, 2)
        return mel + residual

    def parameter_count(self) -> int:
        return sum(parameter.numel() for parameter in self.parameters())
