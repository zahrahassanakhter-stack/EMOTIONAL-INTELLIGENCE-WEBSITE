# ml/model.py
"""
EQLab Neural Scoring Engine - PyTorch MLP with Residual Connections
Production-ready architecture for psychometric assessment scoring
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
from typing import Dict, List, Tuple, Optional
import numpy as np
from dataclasses import dataclass


@dataclass
class ModelConfig:
    """Model architecture configuration"""

    # Input/Output dimensions
    input_dim: int = 30  # 30 Likert responses
    facet_output_dim: int = 15  # 15 facet scores
    domain_output_dim: int = 5  # 5 domain scores
    archetype_output_dim: int = 7  # 7 archetype classes

    # Architecture
    hidden_dims: List[int] = None  # [256, 512, 512, 256]
    use_residual: bool = True
    use_batch_norm: bool = True
    dropout_rate: float = 0.3

    # Activation
    activation: str = 'relu'  # 'relu', 'gelu', 'leaky_relu'

    # Training
    learning_rate: float = 0.001
    weight_decay: float = 1e-4

    def __post_init__(self):
        if self.hidden_dims is None:
            self.hidden_dims = [256, 512, 512, 256]


class ResidualBlock(nn.Module):
    """
    Residual block with batch normalization and dropout
    Implements: output = activation(BatchNorm(Linear(x)) + x)
    """

    def __init__(self, dim: int, dropout: float = 0.3,
                 use_batch_norm: bool = True, activation: str = 'relu'):
        super().__init__()

        self.fc = nn.Linear(dim, dim)
        self.batch_norm = nn.BatchNorm1d(dim) if use_batch_norm else nn.Identity()
        self.dropout = nn.Dropout(dropout)
        self.activation = self._get_activation(activation)

    def _get_activation(self, activation: str):
        """Get activation function"""
        activations = {
            'relu': nn.ReLU(),
            'gelu': nn.GELU(),
            'leaky_relu': nn.LeakyReLU(0.2),
            'elu': nn.ELU()
        }
        return activations.get(activation, nn.ReLU())

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Forward pass with residual connection"""
        identity = x

        out = self.fc(x)
        out = self.batch_norm(out)
        out = self.activation(out)
        out = self.dropout(out)

        # Residual connection
        out = out + identity

        return out


class EQLabMLP(nn.Module):
    """
    Multi-task MLP for EQLab assessment scoring

    Outputs:
        - 15 facet scores (regression, 0-100)
        - 5 domain scores (regression, 0-100)
        - 7 archetype probabilities (classification)
        - Overall EQ score (regression, 0-100)
        - Confidence score (regression, 0-1)
    """

    def __init__(self, config: ModelConfig):
        super().__init__()
        self.config = config

        # Input embedding layer
        self.input_layer = nn.Sequential(
            nn.Linear(config.input_dim, config.hidden_dims[0]),
            nn.BatchNorm1d(config.hidden_dims[0]) if config.use_batch_norm else nn.Identity(),
            self._get_activation(config.activation),
            nn.Dropout(config.dropout_rate)
        )

        # Shared backbone with residual blocks
        self.backbone = self._build_backbone()

        # Task-specific heads
        self.facet_head = self._build_regression_head(
            config.hidden_dims[-1],
            config.facet_output_dim,
            name="facet"
        )

        self.domain_head = self._build_regression_head(
            config.hidden_dims[-1],
            config.domain_output_dim,
            name="domain"
        )

        self.archetype_head = self._build_classification_head(
            config.hidden_dims[-1],
            config.archetype_output_dim
        )

        self.overall_eq_head = self._build_regression_head(
            config.hidden_dims[-1],
            1,
            name="overall_eq"
        )

        self.confidence_head = self._build_confidence_head(
            config.hidden_dims[-1]
        )

        # Initialize weights
        self.apply(self._init_weights)

    def _get_activation(self, activation: str):
        """Get activation function"""
        activations = {
            'relu': nn.ReLU(),
            'gelu': nn.GELU(),
            'leaky_relu': nn.LeakyReLU(0.2),
            'elu': nn.ELU()
        }
        return activations.get(activation, nn.ReLU())

    def _build_backbone(self) -> nn.ModuleList:
        """Build shared backbone with residual connections"""
        layers = nn.ModuleList()

        for i in range(len(self.config.hidden_dims) - 1):
            in_dim = self.config.hidden_dims[i]
            out_dim = self.config.hidden_dims[i + 1]

            # Projection layer if dimensions change
            if in_dim != out_dim:
                layers.append(nn.Sequential(
                    nn.Linear(in_dim, out_dim),
                    nn.BatchNorm1d(out_dim) if self.config.use_batch_norm else nn.Identity(),
                    self._get_activation(self.config.activation),
                    nn.Dropout(self.config.dropout_rate)
                ))

            # Residual block
            if self.config.use_residual:
                layers.append(ResidualBlock(
                    out_dim,
                    dropout=self.config.dropout_rate,
                    use_batch_norm=self.config.use_batch_norm,
                    activation=self.config.activation
                ))

        return layers

    def _build_regression_head(self, in_dim: int, out_dim: int, name: str) -> nn.Module:
        """Build regression head for score prediction"""
        return nn.Sequential(
            nn.Linear(in_dim, in_dim // 2),
            nn.BatchNorm1d(in_dim // 2) if self.config.use_batch_norm else nn.Identity(),
            self._get_activation(self.config.activation),
            nn.Dropout(self.config.dropout_rate / 2),
            nn.Linear(in_dim // 2, out_dim),
            nn.Sigmoid()  # Output in [0, 1], will scale to [0, 100]
        )

    def _build_classification_head(self, in_dim: int, out_dim: int) -> nn.Module:
        """Build classification head for archetype prediction"""
        return nn.Sequential(
            nn.Linear(in_dim, in_dim // 2),
            nn.BatchNorm1d(in_dim // 2) if self.config.use_batch_norm else nn.Identity(),
            self._get_activation(self.config.activation),
            nn.Dropout(self.config.dropout_rate / 2),
            nn.Linear(in_dim // 2, out_dim)
            # No softmax here - will use CrossEntropyLoss
        )

    def _build_confidence_head(self, in_dim: int) -> nn.Module:
        """Build confidence estimation head"""
        return nn.Sequential(
            nn.Linear(in_dim, in_dim // 4),
            nn.BatchNorm1d(in_dim // 4) if self.config.use_batch_norm else nn.Identity(),
            self._get_activation(self.config.activation),
            nn.Dropout(self.config.dropout_rate / 2),
            nn.Linear(in_dim // 4, 1),
            nn.Sigmoid()  # Confidence in [0, 1]
        )

    def _init_weights(self, module):
        """Initialize network weights"""
        if isinstance(module, nn.Linear):
            # He initialization for ReLU-like activations
            nn.init.kaiming_normal_(module.weight, mode='fan_in', nonlinearity='relu')
            if module.bias is not None:
                nn.init.constant_(module.bias, 0)
        elif isinstance(module, nn.BatchNorm1d):
            nn.init.constant_(module.weight, 1)
            nn.init.constant_(module.bias, 0)

    def forward(self, x: torch.Tensor, return_embeddings: bool = False) -> Dict[str, torch.Tensor]:
        """
        Forward pass

        Args:
            x: Input tensor of shape (batch_size, 45) - Likert responses
            return_embeddings: If True, return intermediate embeddings for SHAP

        Returns:
            Dictionary with all predictions
        """
        # Input embedding
        x = self.input_layer(x)

        # Shared backbone
        for layer in self.backbone:
            x = layer(x)

        # Store embeddings for explainability
        embeddings = x if return_embeddings else None

        # Multi-task outputs
        facet_scores = self.facet_head(x) * 100  # Scale to [0, 100]
        domain_scores = self.domain_head(x) * 100  # Scale to [0, 100]
        archetype_logits = self.archetype_head(x)
        overall_eq = self.overall_eq_head(x) * 100  # Scale to [0, 100]
        confidence = self.confidence_head(x)

        outputs = {
            'facet_scores': facet_scores,
            'domain_scores': domain_scores,
            'archetype_logits': archetype_logits,
            'overall_eq': overall_eq,
            'confidence': confidence
        }

        if return_embeddings:
            outputs['embeddings'] = embeddings

        return outputs

    def predict(self, x: torch.Tensor) -> Dict[str, np.ndarray]:
        """
        Inference mode with numpy output

        Args:
            x: Input tensor of shape (batch_size, 45)

        Returns:
            Dictionary with predictions as numpy arrays
        """
        self.eval()
        with torch.no_grad():
            outputs = self.forward(x)

            # Get archetype predictions
            archetype_probs = F.softmax(outputs['archetype_logits'], dim=1)
            archetype_classes = torch.argmax(archetype_probs, dim=1)

            predictions = {
                'facet_scores': outputs['facet_scores'].cpu().numpy(),
                'domain_scores': outputs['domain_scores'].cpu().numpy(),
                'archetype_probs': archetype_probs.cpu().numpy(),
                'archetype_class': archetype_classes.cpu().numpy(),
                'overall_eq': outputs['overall_eq'].cpu().numpy().squeeze(),
                'confidence': outputs['confidence'].cpu().numpy().squeeze()
            }

            return predictions


class MultiTaskLoss(nn.Module):
    """
    Multi-task loss with automatic weighting using uncertainty
    Based on: "Multi-Task Learning Using Uncertainty to Weigh Losses"
    """

    def __init__(self, num_tasks: int = 4):
        super().__init__()
        # Learnable uncertainty parameters (log variance)
        self.log_vars = nn.Parameter(torch.zeros(num_tasks))

    def forward(self, losses: Dict[str, torch.Tensor]) -> Tuple[torch.Tensor, Dict[str, float]]:
        """
        Compute weighted multi-task loss

        Args:
            losses: Dictionary of individual task losses

        Returns:
            total_loss: Weighted sum of losses
            loss_dict: Individual losses for logging
        """
        loss_keys = ['facet_loss', 'domain_loss', 'archetype_loss', 'overall_eq_loss']

        total_loss = 0
        loss_dict = {}

        for i, key in enumerate(loss_keys):
            if key in losses:
                # Weighted loss: L_i / (2 * sigma_i^2) + log(sigma_i)
                precision = torch.exp(-self.log_vars[i])
                weighted_loss = precision * losses[key] + self.log_vars[i]
                total_loss += weighted_loss

                loss_dict[key] = losses[key].item()
                loss_dict[f'{key}_weight'] = precision.item()

        loss_dict['total_loss'] = total_loss.item()

        return total_loss, loss_dict


def create_model(config: Optional[ModelConfig] = None) -> EQLabMLP:
    """
    Factory function to create model

    Args:
        config: Model configuration (uses defaults if None)

    Returns:
        Initialized EQLabMLP model
    """
    if config is None:
        config = ModelConfig()

    model = EQLabMLP(config)

    # Print model summary
    total_params = sum(p.numel() for p in model.parameters())
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)

    print("=" * 80)
    print("EQLab Neural Scoring Engine - Model Summary")
    print("=" * 80)
    print(f"Architecture: MLP with Residual Connections")
    print(f"Input Dimension: {config.input_dim}")
    print(f"Hidden Dimensions: {config.hidden_dims}")
    print(f"Output Tasks: Facet (15), Domain (5), Archetype (7), Overall EQ (1)")
    print(f"\nTotal Parameters: {total_params:,}")
    print(f"Trainable Parameters: {trainable_params:,}")
    print(f"\nResidual Connections: {config.use_residual}")
    print(f"Batch Normalization: {config.use_batch_norm}")
    print(f"Dropout Rate: {config.dropout_rate}")
    print(f"Activation: {config.activation.upper()}")
    print("=" * 80)

    return model


def test_model():
    """Test model forward pass"""
    print("\nTesting model forward pass...")

    # Create model
    config = ModelConfig()
    model = create_model(config)

    # Create dummy input (batch_size=4, 30 questions)
    batch_size = 4
    dummy_input = torch.randint(1, 6, (batch_size, 30)).float()

    print(f"\nInput shape: {dummy_input.shape}")
    print(f"Sample input (first 10 questions): {dummy_input[0, :10].tolist()}")

    # Forward pass
    model.eval()
    with torch.no_grad():
        outputs = model(dummy_input, return_embeddings=True)

    # Print output shapes
    print("\nOutput Shapes:")
    print(f"  Facet Scores: {outputs['facet_scores'].shape} -> {outputs['facet_scores'][0, :3].tolist()}")
    print(f"  Domain Scores: {outputs['domain_scores'].shape} -> {outputs['domain_scores'][0].tolist()}")
    print(f"  Archetype Logits: {outputs['archetype_logits'].shape}")
    print(f"  Overall EQ: {outputs['overall_eq'].shape} -> {outputs['overall_eq'][0].item():.2f}")
    print(f"  Confidence: {outputs['confidence'].shape} -> {outputs['confidence'][0].item():.4f}")
    print(f"  Embeddings: {outputs['embeddings'].shape}")

    # Test predict method
    predictions = model.predict(dummy_input)
    print("\nPrediction Output (numpy arrays):")
    print(f"  Archetype Class: {predictions['archetype_class']}")
    print(f"  Archetype Probs (first sample): {predictions['archetype_probs'][0]}")
    print(f"  Overall EQ: {predictions['overall_eq']}")

    print("\n✓ Model test passed!")


if __name__ == "__main__":
    # Run model test
    test_model()
