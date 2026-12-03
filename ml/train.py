### ml/train.py
"""
EQLab Training Pipeline - Neural Scoring Engine
Complete training loop with early stopping, SHAP explainability, and evaluation
"""

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader, random_split
import pandas as pd
import numpy as np
import json
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import time
from datetime import datetime
try:
    import shap  # optional - not used by the current pipeline
except ImportError:
    shap = None
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    accuracy_score,
    classification_report,
    confusion_matrix
)

from model import EQLabMLP, MultiTaskLoss, ModelConfig, create_model
from preprocess import correct_responses, questionnaire_fingerprint


class EQAssessmentDataset(Dataset):
    """PyTorch Dataset for EQLab assessments"""

    def __init__(self, csv_path: str, metadata_path: str):
        """
        Initialize dataset from CSV

        Args:
            csv_path: Path to CSV file with synthetic data
            metadata_path: Path to metadata JSON
        """
        self.df = pd.read_csv(csv_path)

        with open(metadata_path, 'r') as f:
            self.metadata = json.load(f)

        # Guard 1: dataset and checkpoint must come from the same questionnaire.json
        if self.metadata.get('questionnaire_fingerprint') != questionnaire_fingerprint():
            raise ValueError(
                "metadata.json was not generated from the current questionnaire.json. "
                "Re-run generate_data.py before training."
            )

        # Guard 2: old-format CSVs (no raw columns) are rejected
        raw_cols = [f'raw_q{i + 1}' for i in range(30)]
        q_cols = [f'q{i + 1}' for i in range(30)]
        missing = [c for c in raw_cols if c not in self.df.columns]
        if missing:
            raise ValueError("CSV has no raw_q1..raw_q30 columns (old format). Re-run generate_data.py.")

        # Features = CORRECTED values, computed by the SAME function the API uses
        raw = self.df[raw_cols].values.astype(np.float32)
        self.X = correct_responses(raw)
        if not np.array_equal(self.X, self.df[q_cols].values.astype(np.float32)):
            raise ValueError("q1..q30 in the CSV do not match correct_responses(raw_q1..raw_q30).")

        # Extract targets
        facet_cols = [f'facet_{f}' for f in self.metadata['facets']]
        self.y_facets = self.df[facet_cols].values.astype(np.float32)

        domain_cols = [f'domain_{d}' for d in self.metadata['domains']]
        self.y_domains = self.df[domain_cols].values.astype(np.float32)

        # Archetype labels (convert to indices)
        archetype_map = {arch: idx for idx, arch in enumerate(self.metadata['archetypes'])}
        self.y_archetype = self.df['archetype'].map(archetype_map).values.astype(np.int64)

        # Overall EQ
        self.y_overall_eq = self.df['overall_eq'].values.astype(np.float32)

        # Metadata
        self.age = self.df['age'].values.astype(np.float32)
        self.gender_map = {'M': 0, 'F': 1, 'O': 2}
        self.gender = self.df['gender'].map(self.gender_map).values.astype(np.int64)

        print(f"Loaded dataset: {len(self)} samples")
        print(f"  Features: {self.X.shape}")
        print(f"  Targets: Facets={self.y_facets.shape}, Domains={self.y_domains.shape}, "
              f"Archetypes={self.y_archetype.shape}, Overall EQ={self.y_overall_eq.shape}")

    def __len__(self):
        return len(self.df)

    def __getitem__(self, idx):
        return {
            'input': torch.tensor(self.X[idx]),
            'facet_scores': torch.tensor(self.y_facets[idx]),
            'domain_scores': torch.tensor(self.y_domains[idx]),
            'archetype': torch.tensor(self.y_archetype[idx]),
            'overall_eq': torch.tensor(self.y_overall_eq[idx]),
            'age': torch.tensor(self.age[idx]),
            'gender': torch.tensor(self.gender[idx])
        }


class EarlyStopping:
    """Early stopping to prevent overfitting"""

    def __init__(self, patience: int = 10, min_delta: float = 0.0,
                 mode: str = 'min', verbose: bool = True):
        """
        Args:
            patience: Number of epochs with no improvement to wait
            min_delta: Minimum change to qualify as improvement
            mode: 'min' for loss (lower is better), 'max' for accuracy
            verbose: Print messages
        """
        self.patience = patience
        self.min_delta = min_delta
        self.mode = mode
        self.verbose = verbose
        self.counter = 0
        self.best_score = None
        self.early_stop = False
        self.best_epoch = 0

    def __call__(self, score: float, epoch: int) -> bool:
        """
        Check if training should stop

        Args:
            score: Current validation score
            epoch: Current epoch number

        Returns:
            True if should stop, False otherwise
        """
        if self.mode == 'min':
            score = -score

        if self.best_score is None:
            self.best_score = score
            self.best_epoch = epoch
            return False

        if score > self.best_score + self.min_delta:
            self.best_score = score
            self.best_epoch = epoch
            self.counter = 0
            if self.verbose:
                print(f"  ✓ Validation improved at epoch {epoch}")
        else:
            self.counter += 1
            if self.verbose:
                print(f"  EarlyStopping counter: {self.counter}/{self.patience}")

            if self.counter >= self.patience:
                self.early_stop = True
                if self.verbose:
                    print(f"\n⚠ Early stopping triggered! Best epoch was {self.best_epoch}")
                return True

        return False


class Trainer:
    """Main training class"""

    def __init__(self, model: EQLabMLP, config: ModelConfig,
                 device: str = 'cpu', output_dir: str = 'ml/checkpoints'):
        """
        Initialize trainer

        Args:
            model: EQLabMLP model
            config: Model configuration
            device: 'cpu' or 'cuda'
            output_dir: Directory to save checkpoints
        """
        self.model = model.to(device)
        self.config = config
        self.device = device
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Loss functions
        self.multi_task_loss = MultiTaskLoss(num_tasks=4)
        self.mse_loss = nn.MSELoss()
        self.ce_loss = nn.CrossEntropyLoss()

        # Optimizer
        self.optimizer = optim.Adam(
            model.parameters(),
            lr=config.learning_rate,
            weight_decay=config.weight_decay
        )

        # Learning rate scheduler
        self.scheduler = optim.lr_scheduler.ReduceLROnPlateau(
            self.optimizer,
            mode='min',
            factor=0.5,
            patience=5
        )

        # Metrics storage
        self.history = {
            'train_loss': [], 'val_loss': [],
            'train_facet_mae': [], 'val_facet_mae': [],
            'train_domain_mae': [], 'val_domain_mae': [],
            'train_archetype_acc': [], 'val_archetype_acc': [],
            'learning_rates': []
        }

    def compute_losses(self, outputs: Dict, targets: Dict) -> Dict[str, torch.Tensor]:
        """Compute all task losses"""
        losses = {}

        # Facet loss
        losses['facet_loss'] = self.mse_loss(
            outputs['facet_scores'],
            targets['facet_scores']
        )

        # Domain loss
        losses['domain_loss'] = self.mse_loss(
            outputs['domain_scores'],
            targets['domain_scores']
        )

        # Archetype loss
        losses['archetype_loss'] = self.ce_loss(
            outputs['archetype_logits'],
            targets['archetype']
        )

        # Overall EQ loss
        losses['overall_eq_loss'] = self.mse_loss(
            outputs['overall_eq'].squeeze(),
            targets['overall_eq']
        )

        return losses

    def train_epoch(self, dataloader: DataLoader) -> Dict[str, float]:
        """Train for one epoch"""
        self.model.train()

        epoch_losses = []
        facet_preds, facet_targets = [], []
        domain_preds, domain_targets = [], []
        archetype_preds, archetype_targets = [], []

        for batch in dataloader:
            # Move to device
            inputs = batch['input'].to(self.device)
            targets = {
                'facet_scores': batch['facet_scores'].to(self.device),
                'domain_scores': batch['domain_scores'].to(self.device),
                'archetype': batch['archetype'].to(self.device),
                'overall_eq': batch['overall_eq'].to(self.device)
            }

            # Forward pass
            outputs = self.model(inputs)

            # Compute losses
            losses = self.compute_losses(outputs, targets)
            total_loss, loss_dict = self.multi_task_loss(losses)

            # Backward pass
            self.optimizer.zero_grad()
            total_loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
            self.optimizer.step()

            # Store metrics
            epoch_losses.append(loss_dict['total_loss'])

            facet_preds.append(outputs['facet_scores'].detach().cpu().numpy())
            facet_targets.append(targets['facet_scores'].cpu().numpy())

            domain_preds.append(outputs['domain_scores'].detach().cpu().numpy())
            domain_targets.append(targets['domain_scores'].cpu().numpy())

            archetype_pred = torch.argmax(outputs['archetype_logits'], dim=1)
            archetype_preds.append(archetype_pred.cpu().numpy())
            archetype_targets.append(targets['archetype'].cpu().numpy())

        # Aggregate predictions
        facet_preds = np.concatenate(facet_preds)
        facet_targets = np.concatenate(facet_targets)
        domain_preds = np.concatenate(domain_preds)
        domain_targets = np.concatenate(domain_targets)
        archetype_preds = np.concatenate(archetype_preds)
        archetype_targets = np.concatenate(archetype_targets)

        # Compute metrics
        metrics = {
            'loss': np.mean(epoch_losses),
            'facet_mae': mean_absolute_error(facet_targets, facet_preds),
            'domain_mae': mean_absolute_error(domain_targets, domain_preds),
            'archetype_acc': accuracy_score(archetype_targets, archetype_preds)
        }

        return metrics

    def validate_epoch(self, dataloader: DataLoader) -> Dict[str, float]:
        """Validate for one epoch"""
        self.model.eval()

        epoch_losses = []
        facet_preds, facet_targets = [], []
        domain_preds, domain_targets = [], []
        archetype_preds, archetype_targets = [], []

        with torch.no_grad():
            for batch in dataloader:
                inputs = batch['input'].to(self.device)
                targets = {
                    'facet_scores': batch['facet_scores'].to(self.device),
                    'domain_scores': batch['domain_scores'].to(self.device),
                    'archetype': batch['archetype'].to(self.device),
                    'overall_eq': batch['overall_eq'].to(self.device)
                }

                outputs = self.model(inputs)
                losses = self.compute_losses(outputs, targets)
                total_loss, loss_dict = self.multi_task_loss(losses)

                epoch_losses.append(loss_dict['total_loss'])

                facet_preds.append(outputs['facet_scores'].cpu().numpy())
                facet_targets.append(targets['facet_scores'].cpu().numpy())

                domain_preds.append(outputs['domain_scores'].cpu().numpy())
                domain_targets.append(targets['domain_scores'].cpu().numpy())

                archetype_pred = torch.argmax(outputs['archetype_logits'], dim=1)
                archetype_preds.append(archetype_pred.cpu().numpy())
                archetype_targets.append(targets['archetype'].cpu().numpy())

        facet_preds = np.concatenate(facet_preds)
        facet_targets = np.concatenate(facet_targets)
        domain_preds = np.concatenate(domain_preds)
        domain_targets = np.concatenate(domain_targets)
        archetype_preds = np.concatenate(archetype_preds)
        archetype_targets = np.concatenate(archetype_targets)

        metrics = {
            'loss': np.mean(epoch_losses),
            'facet_mae': mean_absolute_error(facet_targets, facet_preds),
            'domain_mae': mean_absolute_error(domain_targets, domain_preds),
            'archetype_acc': accuracy_score(archetype_targets, archetype_preds)
        }

        return metrics

    def train(self, train_loader: DataLoader, val_loader: DataLoader,
              epochs: int = 100, early_stopping_patience: int = 15) -> Dict:
        """
        Main training loop

        Args:
            train_loader: Training data loader
            val_loader: Validation data loader
            epochs: Maximum number of epochs
            early_stopping_patience: Patience for early stopping

        Returns:
            Training history
        """
        print("\n" + "=" * 80)
        print("STARTING TRAINING")
        print("=" * 80)

        early_stopping = EarlyStopping(
            patience=early_stopping_patience,
            mode='min',
            verbose=True
        )

        best_val_loss = float('inf')
        start_time = time.time()

        for epoch in range(1, epochs + 1):
            epoch_start = time.time()

            # Train
            train_metrics = self.train_epoch(train_loader)

            # Validate
            val_metrics = self.validate_epoch(val_loader)

            # Update scheduler
            self.scheduler.step(val_metrics['loss'])
            current_lr = self.optimizer.param_groups[0]['lr']

            # Store history
            self.history['train_loss'].append(train_metrics['loss'])
            self.history['val_loss'].append(val_metrics['loss'])
            self.history['train_facet_mae'].append(train_metrics['facet_mae'])
            self.history['val_facet_mae'].append(val_metrics['facet_mae'])
            self.history['train_domain_mae'].append(train_metrics['domain_mae'])
            self.history['val_domain_mae'].append(val_metrics['domain_mae'])
            self.history['train_archetype_acc'].append(train_metrics['archetype_acc'])
            self.history['val_archetype_acc'].append(val_metrics['archetype_acc'])
            self.history['learning_rates'].append(current_lr)

            # Print progress
            epoch_time = time.time() - epoch_start
            print(f"\nEpoch {epoch}/{epochs} ({epoch_time:.1f}s)")
            print(f"  Train Loss: {train_metrics['loss']:.4f} | "
                  f"Val Loss: {val_metrics['loss']:.4f}")
            print(f"  Facet MAE - Train: {train_metrics['facet_mae']:.2f} | "
                  f"Val: {val_metrics['facet_mae']:.2f}")
            print(f"  Domain MAE - Train: {train_metrics['domain_mae']:.2f} | "
                  f"Val: {val_metrics['domain_mae']:.2f}")
            print(f"  Archetype Acc - Train: {train_metrics['archetype_acc']:.3f} | "
                  f"Val: {val_metrics['archetype_acc']:.3f}")
            print(f"  LR: {current_lr:.6f}")

            # Save best model
            if val_metrics['loss'] < best_val_loss:
                best_val_loss = val_metrics['loss']
                self.save_checkpoint('best_model.pth', epoch, val_metrics)
                print(f"  ✓ Saved best model (val_loss={best_val_loss:.4f})")

            # Check early stopping
            if early_stopping(val_metrics['loss'], epoch):
                print(f"\n⚠ Training stopped early at epoch {epoch}")
                break

        total_time = time.time() - start_time
        print(f"\n{'=' * 80}")
        print(f"TRAINING COMPLETE - Total time: {total_time / 60:.1f} minutes")
        print(f"Best validation loss: {best_val_loss:.4f}")
        print(f"{'=' * 80}\n")

        return self.history

    def save_checkpoint(self, filename: str, epoch: int, metrics: Dict):
        """Save model checkpoint"""
        checkpoint = {
            'epoch': epoch,
            'model_state_dict': self.model.state_dict(),
            'optimizer_state_dict': self.optimizer.state_dict(),
            'scheduler_state_dict': self.scheduler.state_dict(),
            'metrics': metrics,
            'config': self.config.__dict__,
            'history': self.history
        }

        path = self.output_dir / filename
        torch.save(checkpoint, path)

    def load_checkpoint(self, filename: str):
        """Load model checkpoint"""
        path = self.output_dir / filename
        checkpoint = torch.load(path, map_location=self.device, weights_only=False)

        self.model.load_state_dict(checkpoint['model_state_dict'])
        self.optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
        self.scheduler.load_state_dict(checkpoint['scheduler_state_dict'])
        self.history = checkpoint['history']

        print(f"✓ Loaded checkpoint from epoch {checkpoint['epoch']}")
        return checkpoint


# class SHAPExplainer:
#     """SHAP-based model explainability"""
#
#     def __init__(self, model: EQLabMLP, background_data: torch.Tensor,
#                  metadata: Dict, device: str = 'cpu'):
#         """
#         Initialize SHAP explainer
#
#         Args:
#             model: Trained model
#             background_data: Representative background dataset for SHAP
#             metadata: Dataset metadata with question mappings
#             device: Computation device
#         """
#         self.model = model.to(device)
#         self.device = device
#         self.metadata = metadata
#
#         # Create SHAP explainer
#         self.explainer = shap.DeepExplainer(
#             self.model,
#             background_data.to(device)
#         )
#
#         # Question to facet mapping
#         self.q_to_facet = {int(k): v for k, v in metadata['question_to_facet_mapping'].items()}
#         self.facet_to_domain = metadata['facet_to_domain_mapping']
#
#     def explain_prediction(self, sample: torch.Tensor,
#                            output_type: str = 'domain_scores') -> Dict:
#         """
#         Generate SHAP explanations for a single prediction
#
#         Args:
#             sample: Input tensor (1, 45)
#             output_type: Which output to explain ('facet_scores', 'domain_scores', etc.)
#
#         Returns:
#             Dictionary with SHAP values and feature importance
#         """
#         self.model.eval()
#         sample = sample.to(self.device)
#
#         with torch.no_grad():
#             # Get prediction
#             outputs = self.model(sample)
#
#             # Compute SHAP values
#             shap_values = self.explainer.shap_values(sample)
#
#         # Extract SHAP values for requested output
#         if output_type == 'domain_scores':
#             # SHAP values shape: (n_outputs, batch_size, n_features)
#             # For domain scores: (5, 1, 45)
#             shap_vals = shap_values[1] if isinstance(shap_values, list) else shap_values
#
#             explanations = {}
#             for domain_idx, domain_name in enumerate(self.metadata['domains']):
#                 # Get SHAP values for this domain
#                 domain_shap = shap_vals[domain_idx, 0, :]  # (45,)
#
#                 # Aggregate by facet
#                 facet_importance = {}
#                 for facet in self.metadata['facets']:
#                     # Find questions for this facet
#                     q_indices = [q for q, f in self.q_to_facet.items() if f == facet]
#                     # Sum absolute SHAP values
#                     importance = np.abs(domain_shap[q_indices]).sum()
#                     facet_importance[facet] = float(importance)
#
#                 explanations[domain_name] = {
#                     'prediction': float(outputs['domain_scores'][0, domain_idx]),
#                     'facet_importance': facet_importance,
#                     'top_questions': self._get_top_questions(domain_shap, n=3)
#                 }
#
#         elif output_type == 'facet_scores':
#             shap_vals = shap_values[0] if isinstance(shap_values, list) else shap_values
#
#             explanations = {}
#             for facet_idx, facet_name in enumerate(self.metadata['facets']):
#                 facet_shap = shap_vals[facet_idx, 0, :]
#
#                 explanations[facet_name] = {
#                     'prediction': float(outputs['facet_scores'][0, facet_idx]),
#                     'top_questions': self._get_top_questions(facet_shap, n=3)
#                 }
#
#         return explanations
#
#     def _get_top_questions(self, shap_values: np.ndarray, n: int = 3) -> List[Dict]:
#         """Get top N most important questions"""
#         abs_shap = np.abs(shap_values)
#         top_indices = np.argsort(abs_shap)[-n:][::-1]
#
#         top_questions = []
#         for idx in top_indices:
#             top_questions.append({
#                 'question_number': int(idx + 1),
#                 'facet': self.q_to_facet[idx],
#                 'shap_value': float(shap_values[idx]),
#                 'importance': float(abs_shap[idx])
#             })
#
#         return top_questions
#
#     def plot_feature_importance(self, sample: torch.Tensor,
#                                 domain_name: str, save_path: Optional[str] = None):
#         """Plot feature importance for a specific domain"""
#         sample = sample.to(self.device)
#
#         with torch.no_grad():
#             outputs = self.model(sample)
#             shap_values = self.explainer.shap_values(sample)
#
#         # Get domain index
#         domain_idx = self.metadata['domains'].index(domain_name)
#
#         # Extract SHAP values for this domain
#         if isinstance(shap_values, list):
#             domain_shap = shap_values[1][domain_idx, 0, :]
#         else:
#             domain_shap = shap_values[domain_idx, 0, :]
#
#         # Create plot
#         plt.figure(figsize=(12, 6))
#
#         question_labels = [f'Q{i + 1}' for i in range(30)]
#         colors = ['red' if v < 0 else 'green' for v in domain_shap]
#
#         plt.barh(range(45), domain_shap, color=colors, alpha=0.6)
#         plt.yticks(range(45), question_labels, fontsize=6)
#         plt.xlabel('SHAP Value (Impact on Score)', fontsize=12)
#         plt.title(f'Question Importance for {domain_name.replace("_", " ").title()}',
#                   fontsize=14, weight='bold')
#         plt.axvline(x=0, color='black', linestyle='--', linewidth=0.5)
#         plt.tight_layout()
#
#         if save_path:
#             plt.savefig(save_path, dpi=300, bbox_inches='tight')
#             print(f"✓ Saved SHAP plot to {save_path}")
#
#         plt.close()
#

def plot_training_history(history: Dict, save_dir: str = 'ml/plots'):
    """Plot training metrics"""
    save_dir = Path(save_dir)
    save_dir.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(2, 2, figsize=(15, 10))

    # Loss
    axes[0, 0].plot(history['train_loss'], label='Train', linewidth=2)
    axes[0, 0].plot(history['val_loss'], label='Validation', linewidth=2)
    axes[0, 0].set_xlabel('Epoch')
    axes[0, 0].set_ylabel('Loss')
    axes[0, 0].set_title('Training & Validation Loss')
    axes[0, 0].legend()
    axes[0, 0].grid(alpha=0.3)

    # Facet MAE
    axes[0, 1].plot(history['train_facet_mae'], label='Train', linewidth=2)
    axes[0, 1].plot(history['val_facet_mae'], label='Validation', linewidth=2)
    axes[0, 1].set_xlabel('Epoch')
    axes[0, 1].set_ylabel('MAE')
    axes[0, 1].set_title('Facet Score MAE')
    axes[0, 1].legend()
    axes[0, 1].grid(alpha=0.3)

    # Domain MAE
    axes[1, 0].plot(history['train_domain_mae'], label='Train', linewidth=2)
    axes[1, 0].plot(history['val_domain_mae'], label='Validation', linewidth=2)
    axes[1, 0].set_xlabel('Epoch')
    axes[1, 0].set_ylabel('MAE')
    axes[1, 0].set_title('Domain Score MAE')
    axes[1, 0].legend()
    axes[1, 0].grid(alpha=0.3)

    # Archetype Accuracy
    axes[1, 1].plot(history['train_archetype_acc'], label='Train', linewidth=2)
    axes[1, 1].plot(history['val_archetype_acc'], label='Validation', linewidth=2)
    axes[1, 1].set_xlabel('Epoch')
    axes[1, 1].set_ylabel('Accuracy')
    axes[1, 1].set_title('Archetype Classification Accuracy')
    axes[1, 1].legend()
    axes[1, 1].grid(alpha=0.3)

    plt.tight_layout()
    path = save_dir / 'training_history.png'
    plt.savefig(path, dpi=300, bbox_inches='tight')
    print(f"✓ Saved training history plot to {path}")
    plt.close()


def main():
    """Main training pipeline"""
    print("\n" + "=" * 80)
    print("EQLab Neural Scoring Engine - Training Pipeline")
    print("=" * 80 + "\n")

    # Configuration
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    print(f"Using device: {device}\n")

    # Load dataset
    print("Loading dataset...")
    dataset = EQAssessmentDataset(
        csv_path='ml/data/oecd_synthetic_data.csv',
        metadata_path='ml/data/metadata.json'
    )

    # Split dataset (80% train, 20% validation)
    train_size = int(0.8 * len(dataset))
    val_size = len(dataset) - train_size
    train_dataset, val_dataset = random_split(
        dataset,
        [train_size, val_size],
        generator=torch.Generator().manual_seed(42)
    )

    print(f"  Train samples: {len(train_dataset)}")
    print(f"  Validation samples: {len(val_dataset)}\n")

    # Create data loaders
    train_loader = DataLoader(
        train_dataset,
        batch_size=64,
        shuffle=True,
        num_workers=0
    )

    val_loader = DataLoader(
        val_dataset,
        batch_size=64,
        shuffle=False,
        num_workers=0
    )

    # Create model
    config = ModelConfig(
        hidden_dims=[256, 512, 512, 256],
        use_residual=True,
        use_batch_norm=True,
        dropout_rate=0.3,
        learning_rate=0.001
    )

    model = create_model(config)

    # Create trainer
    trainer = Trainer(model, config, device=device)

    # Train model (early stopping, patience 15, stops before 100 if validation stops improving)
    history = trainer.train(
        train_loader,
        val_loader,
        epochs=100,
        early_stopping_patience=15
    )

    # Plot training history
    print("\nGenerating training plots...")
    plot_training_history(history)

    # Reload the best checkpoint (SHAP block disabled: SHAPExplainer is commented out above;
    # the API uses gradient-based importance instead)
    print("\nLoading best model...")
    trainer.load_checkpoint('best_model.pth')

    print("\n" + "=" * 80)
    print("TRAINING PIPELINE COMPLETE")
    print("=" * 80)
    print(f"\nCheckpoints saved to: ml/checkpoints/")
    print(f"Plots saved to: ml/plots/training_history.png")
    print(f"\nBest model ready for inference!")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    main()
