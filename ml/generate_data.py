# ml/generate_data.py
"""
EQLab Synthetic Data Generator - OECD SSES Framework
Generates realistic assessment responses with archetype labeling and Gaussian noise
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import List, Tuple, Dict
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preprocess as pp

np.random.seed(42)


class OECDFramework:
    """Questionnaire structure - READ FROM questionnaire.json (single source of truth)"""

    # Domain -> Facets (order = model output order)
    DOMAINS = pp.domain_to_facets()

    # 1-based positions (= question_id) of reverse-worded items, e.g. [6, 24, 30]
    REVERSE_POSITIONS = pp.reverse_positions()

    @classmethod
    def get_question_to_facet_mapping(cls) -> Dict[int, str]:
        """Map 0-based question index (0-29) to facet"""
        return pp.question_to_facet()

    @classmethod
    def get_facet_to_domain_mapping(cls) -> Dict[str, str]:
        """Map facets to their parent domains (facet order = model output order)"""
        return pp.facet_to_domain()


class ArchetypeGenerator:
    """Generate archetypal profiles based on OECD domains"""

    ARCHETYPES = {
        'empathetic_leader': {
            'collaboration': (75, 90),
            'engagement_with_others': (75, 90),
            'emotional_regulation': (60, 80),
            'task_performance': (60, 80),
            'open_mindedness': (55, 75)
        },
        'resilient_achiever': {
            'emotional_regulation': (80, 95),
            'task_performance': (80, 95),
            'collaboration': (55, 75),
            'engagement_with_others': (50, 70),
            'open_mindedness': (55, 75)
        },
        'creative_innovator': {
            'open_mindedness': (80, 95),
            'curiosity': (85, 95),
            'creativity': (85, 95),
            'emotional_regulation': (50, 70),
            'task_performance': (50, 70),
            'collaboration': (55, 75),
            'engagement_with_others': (60, 80)
        },
        'team_harmony_specialist': {
            'collaboration': (80, 95),
            'empathy': (85, 95),
            'trust': (80, 95),
            'engagement_with_others': (40, 60),
            'emotional_regulation': (60, 80),
            'task_performance': (55, 75),
            'open_mindedness': (50, 70)
        },
        'disciplined_individualist': {
            'task_performance': (80, 95),
            'responsibility': (85, 95),
            'persistence': (85, 95),
            'collaboration': (35, 55),
            'engagement_with_others': (35, 55),
            'emotional_regulation': (60, 80),
            'open_mindedness': (50, 70)
        },
        'social_navigator': {
            'engagement_with_others': (80, 95),
            'open_mindedness': (75, 90),
            'collaboration': (60, 80),
            'emotional_regulation': (55, 75),
            'task_performance': (50, 70)
        },
        'emotionally_developing': {
            'emotional_regulation': (20, 45),
            'task_performance': (25, 45),
            'collaboration': (25, 45),
            'open_mindedness': (25, 45),
            'engagement_with_others': (25, 45)
        }
    }

    # Distribution weights for realistic population modeling
    ARCHETYPE_WEIGHTS = {
        'empathetic_leader': 0.12,
        'resilient_achiever': 0.15,
        'creative_innovator': 0.10,
        'team_harmony_specialist': 0.13,
        'disciplined_individualist': 0.12,
        'social_navigator': 0.18,
        'emotionally_developing': 0.20
    }

    @classmethod
    def sample_archetype(cls) -> str:
        """Sample an archetype based on population distribution"""
        archetypes = list(cls.ARCHETYPE_WEIGHTS.keys())
        weights = list(cls.ARCHETYPE_WEIGHTS.values())
        return np.random.choice(archetypes, p=weights)

    @classmethod
    def generate_target_scores(cls, archetype: str, noise_sigma: float = 5.0) -> Dict[str, float]:
        """
        Generate domain and facet scores for a given archetype

        Args:
            archetype: One of the 7 defined archetypes
            noise_sigma: Standard deviation for Gaussian noise (default 5.0)

        Returns:
            Dictionary with domain and facet scores (0-100 scale)
        """
        profile = cls.ARCHETYPES[archetype]
        scores = {}

        # Get framework mappings
        facet_to_domain = OECDFramework.get_facet_to_domain_mapping()

        # Generate facet scores
        for facet in facet_to_domain.keys():
            domain = facet_to_domain[facet]

            # Check if there's a facet-specific override
            if facet in profile:
                low, high = profile[facet]
            # Otherwise use domain-level range
            elif domain in profile:
                low, high = profile[domain]
            # Fallback to moderate range
            else:
                low, high = (45, 65)

            # Sample from uniform distribution + Gaussian noise
            base_score = np.random.uniform(low, high)
            noisy_score = base_score + np.random.normal(0, noise_sigma)

            # Clip to valid range [0, 100]
            scores[facet] = np.clip(noisy_score, 0, 100)

        # Calculate domain scores (average of facets)
        for domain, facets in OECDFramework.DOMAINS.items():
            scores[domain] = np.mean([scores[f] for f in facets])

        return scores


class ResponseSimulator:
    """Simulate realistic Likert-scale responses from target scores"""

    @staticmethod
    def score_to_response(target_score: float, noise_sigma: float = 0.5) -> int:
        """
        Convert a 0-100 facet score to the CORRECTED 1-5 value
        (higher = more of the skill, i.e. the answer to a positively worded item).
        """
        base_response = 1 + (target_score / 100) * 4
        noisy_response = base_response + np.random.normal(0, noise_sigma)
        return int(np.clip(np.round(noisy_response), 1, 5))

    @classmethod
    def generate_responses(cls, facet_scores: Dict[str, float],
                           noise_sigma: float = 0.5) -> Tuple[List[int], List[int]]:
        """
        Returns (corrected, raw), each a list of 30 values.
        corrected: what the model sees (higher = more of the skill)
        raw: what a respondent would actually tick; reverse-worded items
             (questionnaire.json) are flipped with 6 - corrected
        """
        q_to_facet = OECDFramework.get_question_to_facet_mapping()
        corrected = [
            cls.score_to_response(facet_scores[q_to_facet[q_idx]], noise_sigma)
            for q_idx in range(30)
        ]
        raw = [int(v) for v in pp.raw_from_corrected(corrected)]
        return corrected, raw


class DataGenerator:
    """Main data generation pipeline"""

    def __init__(self, n_samples: int = 2500, noise_sigma: float = 5.0):
        """
        Initialize data generator

        Args:
            n_samples: Number of synthetic samples to generate
            noise_sigma: Standard deviation for Gaussian noise
        """
        self.n_samples = n_samples
        self.noise_sigma = noise_sigma
        self.framework = OECDFramework()

    def generate_metadata(self) -> Dict:
        """Generate realistic demographic metadata"""
        # Age distribution: skewed toward young adults (common for EQ assessments)
        age = int(np.clip(np.random.gamma(4, 5) + 16, 16, 65))

        # Gender distribution
        gender = np.random.choice(['M', 'F', 'O'], p=[0.48, 0.48, 0.04])

        return {'age': age, 'gender': gender}

    def generate_sample(self) -> Dict:
        """Generate a single complete assessment sample"""
        # 1. Sample archetype
        archetype = ArchetypeGenerator.sample_archetype()

        # 2. Generate target scores with noise
        scores = ArchetypeGenerator.generate_target_scores(
            archetype,
            noise_sigma=self.noise_sigma
        )

        # 3. Simulate Likert responses
        corrected, raw = ResponseSimulator.generate_responses(scores)

        # 4. Generate metadata
        metadata = self.generate_metadata()

        # 5. Calculate overall EQ score
        domain_scores = [scores[d] for d in self.framework.DOMAINS.keys()]
        overall_eq = np.mean(domain_scores)

        # 6. Compile sample
        sample = {
            # CORRECTED responses (30) - model input, higher = more of the skill
            **{f'q{i + 1}': corrected[i] for i in range(30)},

            # RAW responses (30) - what the respondent ticked (stored in MySQL)
            **{f'raw_q{i + 1}': raw[i] for i in range(30)},

            # Reverse flags from questionnaire.json
            **{f'q{i + 1}_reverse': ((i + 1) in OECDFramework.REVERSE_POSITIONS)
               for i in range(30)},

            # Facet scores (15)
            **{f'facet_{facet}': scores[facet]
               for facet in self.framework.get_facet_to_domain_mapping().keys()},

            # Domain scores (5)
            **{f'domain_{domain}': scores[domain]
               for domain in self.framework.DOMAINS.keys()},

            # Overall metrics
            'overall_eq': overall_eq,
            'archetype': archetype,

            # Metadata
            **metadata
        }

        return sample

    def generate_dataset(self) -> pd.DataFrame:
        """Generate complete dataset"""
        print(f"Generating {self.n_samples} synthetic OECD SSES samples...")
        print(f"Gaussian noise σ = {self.noise_sigma}")

        samples = [self.generate_sample() for _ in range(self.n_samples)]
        df = pd.DataFrame(samples)

        # Safety check: corrected columns must equal preprocess.correct_responses(raw)
        raw_cols = [f'raw_q{i + 1}' for i in range(30)]
        q_cols = [f'q{i + 1}' for i in range(30)]
        assert np.array_equal(pp.correct_responses(df[raw_cols].values),
                              df[q_cols].values.astype(np.float32)), "raw/corrected mismatch"

        # Add percentile ranks (based on overall_eq)
        df['percentile'] = df['overall_eq'].rank(pct=True) * 100

        print(f"\n✓ Generated {len(df)} samples")
        print(f"\nArchetype Distribution:")
        print(df['archetype'].value_counts(normalize=True).sort_index())

        print(f"\nOverall EQ Statistics:")
        print(df['overall_eq'].describe())

        return df

    def save_dataset(self, df: pd.DataFrame, output_dir: str = 'ml/data'):
        """Save dataset and metadata"""
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        # Save main dataset
        csv_path = f"{output_dir}/oecd_synthetic_data.csv"
        df.to_csv(csv_path, index=False)
        print(f"\n✓ Saved dataset to {csv_path}")

        # Save metadata
        metadata = {
            'n_samples': len(df),
            'noise_sigma': self.noise_sigma,
            'framework': 'OECD SSES',
            'domains': pp.domains(),
            'facets': pp.facets(),
            'archetypes': list(ArchetypeGenerator.ARCHETYPES.keys()),
            'reverse_positions_1based': OECDFramework.REVERSE_POSITIONS,
            'input_convention': 'corrected: model input = preprocess.correct_responses(raw); higher = more of the skill',
            'questionnaire_version': pp.load_questionnaire()['version'],
            'questionnaire_fingerprint': pp.questionnaire_fingerprint(),
            'question_to_facet_mapping': self.framework.get_question_to_facet_mapping(),
            'facet_to_domain_mapping': self.framework.get_facet_to_domain_mapping()
        }

        meta_path = f"{output_dir}/metadata.json"
        with open(meta_path, 'w') as f:
            json.dump(metadata, f, indent=2)
        print(f"✓ Saved metadata to {meta_path}")

        # Generate summary statistics
        self._save_summary_stats(df, output_dir)

    def _save_summary_stats(self, df: pd.DataFrame, output_dir: str):
        """Generate and save summary statistics"""
        stats = {
            'overall_eq': df['overall_eq'].describe().to_dict(),
            'archetype_distribution': df['archetype'].value_counts().to_dict(),
            'age_distribution': df['age'].describe().to_dict(),
            'gender_distribution': df['gender'].value_counts().to_dict(),
            'domain_correlations': df[[f'domain_{d}' for d in self.framework.DOMAINS.keys()]].corr().to_dict()
        }

        stats_path = f"{output_dir}/summary_stats.json"
        with open(stats_path, 'w') as f:
            json.dump(stats, f, indent=2)
        print(f"✓ Saved summary statistics to {stats_path}")


def main():
    """Main execution function"""
    # Generate 2,500 samples with σ=5 Gaussian noise
    generator = DataGenerator(n_samples=2500, noise_sigma=5.0)

    # Generate dataset
    df = generator.generate_dataset()

    # Save to disk
    generator.save_dataset(df)

    # Display sample
    print("\n" + "=" * 80)
    print("SAMPLE RECORD (first 3 questions + scores):")
    print("=" * 80)
    sample = df.iloc[0]
    print(f"\nArchetype: {sample['archetype']}")
    print(f"Age: {sample['age']}, Gender: {sample['gender']}")
    print(f"\nPos 6 (reverse item): raw={sample['raw_q6']} -> corrected={sample['q6']}")
    print(f"Reverse flags: q1={sample['q1_reverse']}, q6={sample['q6_reverse']}, q24={sample['q24_reverse']}")
    print(f"\nFacet - Stress Resistance: {sample['facet_stress_resistance']:.2f}")
    print(f"Domain - Emotional Regulation: {sample['domain_emotional_regulation']:.2f}")
    print(f"Overall EQ: {sample['overall_eq']:.2f}")
    print(f"Percentile: {sample['percentile']:.1f}%")

    print("\n" + "=" * 80)
    print("✓ Data generation complete!")
    print("=" * 80)


if __name__ == "__main__":
    main()