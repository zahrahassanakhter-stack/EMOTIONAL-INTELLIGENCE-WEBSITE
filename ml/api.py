
## ml/api.py
"""
EQLab Neural Scoring Engine - FastAPI Microservice
4 Core Functions: Score Evaluation, Profile Generation, Growth Tracking, Adaptive Update
"""

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, validator
from typing import List, Dict, Optional, Tuple
import torch
import numpy as np
import json
from pathlib import Path
from datetime import datetime
import logging

from model import EQLabMLP, ModelConfig, create_model
from preprocess import correct_responses, reverse_flags, questionnaire_fingerprint

BASE_DIR = Path(__file__).resolve().parent   # = the ml/ folder, whatever the working directory is

## Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

## Initialize FastAPI app
app = FastAPI(
    title="EQLab Neural Scoring Engine API",
    description="AI-powered emotional intelligence assessment and adaptive learning platform",
    version="1.0.0"
)

## CORS middleware for PHP integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

## Global model and metadata
MODEL = None
METADATA = None
DEVICE = 'cpu'
ARCHETYPE_NAMES = [
    'empathetic_leader',
    'resilient_achiever',
    'creative_innovator',
    'team_harmony_specialist',
    'disciplined_individualist',
    'social_navigator',
    'emotionally_developing'
]


## ============================================================================
## PYDANTIC MODELS (Request/Response Schemas)
## ============================================================================

class AssessmentInput(BaseModel):
    """Input schema for assessment responses"""
    responses: List[int] = Field(..., min_length=30, max_length=30,
                                 description="30 RAW Likert answers (1-5) in question_id order 1-30, exactly as "
                                             "the respondent chose them. Do NOT reverse-code before sending.")
    is_reverse: Optional[List[bool]] = Field(None, description="DEPRECATED - ignored. Reverse flags come from "
                                                              "the server's questionnaire.json.")
    age: Optional[int] = Field(None, ge=16, le=100, description="User age")
    gender: Optional[str] = Field(None, description="User gender (M/F/O)")

    @validator('responses')
    def validate_responses(cls, v):
        if not all(1 <= r <= 5 for r in v):
            raise ValueError('All responses must be between 1 and 5')
        return v


class FacetScore(BaseModel):
    """Individual facet score"""
    name: str
    score: float = Field(..., ge=0, le=100)
    domain: str


class DomainScore(BaseModel):
    """Domain aggregate score"""
    name: str
    score: float = Field(..., ge=0, le=100)
    facets: List[str]


class SHAPExplanation(BaseModel):
    """SHAP-based feature importance"""
    question_number: int
    facet: str
    importance: float
    impact_direction: str  # 'positive' or 'negative'


class ScoreEvaluationResponse(BaseModel):
    """Response for Function 1: Score Evaluation"""
    facet_scores: List[FacetScore]
    domain_scores: List[DomainScore]
    overall_eq: float = Field(..., ge=0, le=100)
    percentile: float = Field(..., ge=0, le=100)
    confidence: float = Field(..., ge=0, le=1)
    shap_explanations: Dict[str, List[SHAPExplanation]]
    timestamp: str


class LessonArea(BaseModel):
    """One recommended lesson area (domain level)"""
    priority: int                 # 1 = most needed
    domain: str                   # machine key, e.g. 'emotional_regulation'
    domain_label: str             # display name
    focus: str                    # what the lessons in this area cover
    reason: str                   # why it was recommended
    suggested_level: str          # 'Beginner' | 'Intermediate' | 'Advanced'


class ProfileGenerationResponse(BaseModel):
    """Response for Function 2: Profile Generation"""
    profile_type: str
    archetype_probabilities: Dict[str, float]
    strengths: List[str]                      # domain keys, strongest first
    weaknesses: List[str]                     # domain keys, weakest first
    recommended_lesson_areas: List[LessonArea]
    recommended_actions: List[str]
    top_priority_facets: List[str] = []       # deprecated: always empty (facet scores not reported)


class GrowthTrackingInput(BaseModel):
    """Input for Function 3: Growth Tracking"""
    current_scores: Dict[str, float]
    previous_scores: Dict[str, float]
    session_date_current: str
    session_date_previous: str


class GrowthTrackingResponse(BaseModel):
    """Response for Function 3: Growth Tracking"""
    domain_deltas: Dict[str, float]
    facet_deltas: Dict[str, float]
    growth_trajectory: str  # 'improving', 'stable', 'declining'
    predicted_next_scores: Dict[str, float]
    improvement_rate: float  # percentage
    insights: List[str]


class AdaptiveUpdateInput(BaseModel):
    """Input for Function 4: Adaptive Profile Update"""
    profile_data: Dict
    lesson_completion_logs: List[Dict]
    current_scores: Dict[str, float]


class AdaptiveUpdateResponse(BaseModel):
    """Response for Function 4: Adaptive Profile Update"""
    updated_profile_status: str
    strength_shifts: List[str]
    weakness_shifts: List[str]
    justification: str
    recommended_next_lessons: List[str]


## ============================================================================
## HELPER FUNCTIONS
## ============================================================================

def load_model_and_metadata():
    """Load trained model and metadata"""
    global MODEL, METADATA, DEVICE

    try:
        # Load metadata
        metadata_path = BASE_DIR / 'data' / 'metadata.json'
        with open(metadata_path, 'r') as f:
            METADATA = json.load(f)

        # Refuse to serve a model trained on a different questionnaire / reverse convention
        if METADATA.get('questionnaire_fingerprint') != questionnaire_fingerprint():
            raise RuntimeError(
                "Model/metadata do not match the current questionnaire.json. "
                "Re-run generate_data.py and train.py, then restart the API."
            )

        # Create model
        config = ModelConfig()
        MODEL = create_model(config)

        # Load trained weights
        checkpoint_path = BASE_DIR / 'checkpoints' / 'best_model.pth'
        checkpoint = torch.load(checkpoint_path, map_location=DEVICE, weights_only=False)
        MODEL.load_state_dict(checkpoint['model_state_dict'])
        MODEL.eval()

        logger.info(f"✓ Model loaded successfully from {checkpoint_path}")
        logger.info(f"✓ Trained for {checkpoint['epoch']} epochs")
        logger.info(f"✓ Validation metrics: {checkpoint['metrics']}")

    except Exception as e:
        logger.error(f"Failed to load model: {e}")
        raise


def apply_reverse_coding(responses: List[int], client_flags: Optional[List[bool]] = None) -> np.ndarray:
    """
    RAW answers -> CORRECTED values (higher = more of the skill).
    Reverse flags come ONLY from the server-side questionnaire.json (via preprocess.py).
    Client-supplied flags are never used; a mismatch is just logged.
    """
    if client_flags is not None and list(client_flags) != reverse_flags():
        logger.warning("Client is_reverse differs from server questionnaire config - client flags ignored.")
    return correct_responses(responses)


def compute_percentile(overall_eq: float) -> float:
    """
    Compute percentile rank based on overall EQ score
    Using normal distribution approximation (mean=63.28, std=14.63 from training data)
    """
    mean = 63.28
    std = 14.63

    from scipy.stats import norm
    percentile = norm.cdf(overall_eq, loc=mean, scale=std) * 100
    return float(np.clip(percentile, 0, 100))


def compute_gradient_importance(model: EQLabMLP, input_tensor: torch.Tensor,
                                output_key: str = 'domain_scores') -> np.ndarray:
    """
    Compute gradient-based feature importance (alternative to SHAP)
    """
    input_tensor.requires_grad = True

    outputs = model(input_tensor)

    # Get output to explain
    if output_key == 'domain_scores':
        output = outputs['domain_scores'].sum()
    elif output_key == 'facet_scores':
        output = outputs['facet_scores'].sum()
    else:
        output = outputs['overall_eq']

    # Compute gradients
    output.backward()

    # Get absolute gradients as importance
    importance = input_tensor.grad.abs().detach().cpu().numpy().squeeze()

    return importance


def get_top_contributing_questions(importance: np.ndarray, n: int = 5) -> List[Dict]:
    """Get top N most important questions"""
    top_indices = np.argsort(importance)[-n:][::-1]

    q_to_facet = {int(k): v for k, v in METADATA['question_to_facet_mapping'].items()}

    explanations = []
    for idx in top_indices:
        explanations.append({
            'question_number': int(idx + 1),
            'facet': q_to_facet[idx],
            'importance': float(importance[idx]),
            'impact_direction': 'positive'  # Simplified for gradient-based
        })

    return explanations


def determine_archetype(archetype_probs: np.ndarray) -> str:
    """Determine primary archetype from probabilities"""
    archetype_idx = np.argmax(archetype_probs)
    return ARCHETYPE_NAMES[archetype_idx]


def identify_strengths_weaknesses(domain_scores: Dict[str, float]) -> Tuple[List[str], List[str]]:
    """Identify strengths and weaknesses based on domain scores"""
    sorted_domains = sorted(domain_scores.items(), key=lambda x: x[1], reverse=True)

    strengths = [d[0] for d in sorted_domains[:2]]  # Top 2, strongest first
    weaknesses = [d[0] for d in sorted_domains[-2:]][::-1]  # Bottom 2, weakest first

    return strengths, weaknesses


def get_priority_facets(facet_scores: Dict[str, float]) -> List[str]:
    """Get top 3 priority facets for improvement (lowest scores)"""
    sorted_facets = sorted(facet_scores.items(), key=lambda x: x[1])
    return [f[0] for f in sorted_facets[:3]]


## Lesson-area catalogue (domain level). Focus text only describes what the
## 30 questionnaire items actually measure.
DOMAIN_LABELS = {
    'emotional_regulation': 'Emotional Regulation',
    'task_performance': 'Task Performance',
    'collaboration': 'Collaboration',
    'open_mindedness': 'Open-Mindedness',
    'engagement_with_others': 'Engagement with Others',
}

LESSON_FOCUS = {
    'emotional_regulation': 'Staying calm under pressure and handling upset feelings',
    'task_performance': 'Planning, organisation and following through on tasks',
    'collaboration': 'Showing interest in others, empathy and working well in teams',
    'open_mindedness': 'Curiosity, trying new things and creative thinking',
    'engagement_with_others': 'Social confidence, starting conversations and handling social situations',
}

## Provisional starting-level bands on the 0-100 model scale.
## NOT validated cut-offs: they only choose a starting lesson difficulty.
LEVEL_BANDS = (40.0, 65.0)


def suggest_level(score: float) -> str:
    """Suggest a starting lesson difficulty from a domain score"""
    if score < LEVEL_BANDS[0]:
        return 'Beginner'
    if score < LEVEL_BANDS[1]:
        return 'Intermediate'
    return 'Advanced'


def build_lesson_areas(domain_scores: Dict[str, float], weaknesses: List[str]) -> List[Dict]:
    """One lesson area per weak domain, weakest first"""
    areas = []
    for rank, domain in enumerate(weaknesses, start=1):
        score = domain_scores[domain]
        label = DOMAIN_LABELS.get(domain, domain.replace('_', ' ').title())
        areas.append({
            'priority': rank,
            'domain': domain,
            'domain_label': label,
            'focus': LESSON_FOCUS.get(domain, label),
            'reason': (f"{label} is one of your two lowest domains "
                       f"relative to your other results ({score:.0f}/100)."),
            'suggested_level': suggest_level(score),
        })
    return areas


## ============================================================================
## API ENDPOINTS
## ============================================================================

@app.on_event("startup")
async def startup_event():
    """Load model on startup"""
    load_model_and_metadata()


@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "service": "EQLab Neural Scoring Engine",
        "status": "running",
        "version": "1.0.0",
        "model_loaded": MODEL is not None
    }


@app.post("/api/v1/evaluate-scores", response_model=ScoreEvaluationResponse)
async def evaluate_scores(assessment: AssessmentInput):
    try:
        # Apply reverse coding
        processed_responses = apply_reverse_coding(assessment.responses, assessment.is_reverse)

        # Convert to tensor and ensure it's a batch of 1
        input_tensor = torch.tensor(processed_responses).unsqueeze(0).float()

        # Get predictions
        with torch.no_grad():
            predictions = MODEL.predict(input_tensor)

        # --- FIX STARTS HERE ---
        # Flatten ensures these are 1D arrays we can index
        facet_scores_raw = predictions['facet_scores'].flatten()
        domain_scores_raw = predictions['domain_scores'].flatten()

        # .item() is the safe way to get a single number from a 0-d or 1-d tensor
        overall_eq = float(predictions['overall_eq'].item())
        confidence = float(predictions['confidence'].item())
        # --- FIX ENDS HERE ---

        # Build facet scores with metadata
        facet_scores = []
        facet_to_domain = METADATA['facet_to_domain_mapping']

        for idx, facet_name in enumerate(METADATA['facets']):
            score = float(facet_scores_raw[idx])
            facet_scores.append(FacetScore(
                name=facet_name,
                score=score,
                domain=facet_to_domain[facet_name]
            ))

        # Build domain scores
        domain_scores = []
        for idx, domain_name in enumerate(METADATA['domains']):
            score = float(domain_scores_raw[idx])
            domain_facets = [f for f, d in facet_to_domain.items() if d == domain_name]
            domain_scores.append(DomainScore(
                name=domain_name,
                score=score,
                facets=domain_facets
            ))

        percentile = compute_percentile(overall_eq)
        importance = compute_gradient_importance(MODEL, input_tensor.clone(), 'domain_scores')

        shap_explanations = {}
        for domain_name in METADATA['domains']:
            top_questions = get_top_contributing_questions(importance, n=3)
            shap_explanations[domain_name] = [SHAPExplanation(**q) for q in top_questions]

        return ScoreEvaluationResponse(
            facet_scores=facet_scores,
            domain_scores=domain_scores,
            overall_eq=overall_eq,
            percentile=percentile,
            confidence=confidence,
            shap_explanations=shap_explanations,
            timestamp=datetime.now().isoformat()
        )

    except Exception as e:
        logger.error(f"Error in evaluate_scores: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Score evaluation failed: {str(e)}"
        )


@app.post("/api/v1/generate-profile", response_model=ProfileGenerationResponse)
async def generate_profile(assessment: AssessmentInput):
    try:
        score_response = await evaluate_scores(assessment)
        processed_responses = apply_reverse_coding(assessment.responses, assessment.is_reverse)
        input_tensor = torch.tensor(processed_responses).unsqueeze(0).float()

        with torch.no_grad():
            predictions = MODEL.predict(input_tensor)

        # --- FIX FOR ARCHETYPES ---
        archetype_probs = predictions['archetype_probs'].flatten()
        archetype_probs_dict = {
            ARCHETYPE_NAMES[i]: float(archetype_probs[i])
            for i in range(len(ARCHETYPE_NAMES))
        }

        profile_type = determine_archetype(archetype_probs)
        # ---------------------------

        domain_scores_dict = {ds.name: ds.score for ds in score_response.domain_scores}
        strengths, weaknesses = identify_strengths_weaknesses(domain_scores_dict)
        recommendations = generate_recommendations(profile_type, weaknesses)
        lesson_areas = build_lesson_areas(domain_scores_dict, weaknesses)

        return ProfileGenerationResponse(
            profile_type=profile_type,
            archetype_probabilities=archetype_probs_dict,
            strengths=strengths,
            weaknesses=weaknesses,
            recommended_lesson_areas=lesson_areas,
            recommended_actions=recommendations
        )

    except Exception as e:
        logger.error(f"Error in generate_profile: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Profile generation failed: {str(e)}"
        )


@app.post("/api/v1/adaptive-update", response_model=AdaptiveUpdateResponse)
async def adaptive_profile_update(update_input: AdaptiveUpdateInput):
    try:
        # 1. Access data safely (handling both dict and Pydantic objects)
        profile_data = update_input.profile_data
        lessons = update_input.lesson_completion_logs
        current_scores = update_input.current_scores

        # 2. Analyze lesson completion
        completed_domains = set()
        for lesson in lessons:
            # Handle potential dict or object access
            is_completed = lesson.get('completed') if isinstance(lesson, dict) else getattr(lesson, 'completed', False)
            target = lesson.get('target_domain') if isinstance(lesson, dict) else getattr(lesson, 'target_domain', '')
            if is_completed:
                completed_domains.add(target)

        # 3. Extract scores (Ensuring we get numbers, not tensors)
        # Assuming keys are like 'emotional_regulation' or 'domain_emotional_regulation'
        domain_scores = {}
        for k, v in current_scores.items():
            # If your evaluate_scores returns 'domain_scores' as a list,
            # you may need to map them back to names using METADATA['domains']
            domain_scores[k] = float(v.item()) if hasattr(v, 'item') else float(v)

        # 4. Identify Strengths/Weaknesses (Top 2 / Bottom 2)
        sorted_domains = sorted(domain_scores.items(), key=lambda x: x[1], reverse=True)
        current_strengths = [d[0] for d in sorted_domains[:2]]
        current_weaknesses = [d[0] for d in sorted_domains[-2:]]

        # 5. Handle Previous Data safely
        # Use .get() in case the PHP side sends an empty profile
        prev_strengths = profile_data.get('strengths', [])
        prev_weaknesses = profile_data.get('weaknesses', [])

        strength_shifts = [f"{d} is now a strength" for d in current_strengths if d not in prev_strengths]
        weakness_shifts = [f"{d} needs attention" for d in current_weaknesses if d not in prev_weaknesses]

        # 6. Determine Status
        if strength_shifts:
            updated_status = "profile_improved"
        elif weakness_shifts:
            updated_status = "attention_needed"
        else:
            updated_status = "stable"

        # 7. Final logic calls
        justification = generate_adaptive_justification(
            strength_shifts, weakness_shifts, completed_domains, updated_status
        )

        # Ensure recommended_lessons returns a list of strings
        recommended_lessons = recommend_next_lessons(current_weaknesses, list(completed_domains))

        return AdaptiveUpdateResponse(
            updated_profile_status=updated_status,
            strength_shifts=strength_shifts,
            weakness_shifts=weakness_shifts,
            justification=justification,
            recommended_next_lessons=recommended_lessons
        )

    except Exception as e:
        logger.error(f"Error in adaptive_update: {e}")
        # Detailed error for debugging your FYP
        raise HTTPException(
            status_code=500,
            detail=f"Adaptive update failed: {str(e)}"
        )
## ============================================================================
## UTILITY FUNCTIONS FOR RECOMMENDATIONS
## ============================================================================

def generate_recommendations(archetype: str, weaknesses: List[str]) -> List[str]:
    """Generate personalized recommendations based on archetype and weaknesses"""
    recommendations = []

    # Archetype-specific recommendations
    archetype_recs = {
        'empathetic_leader': [
            "Continue leveraging your natural empathy in team settings",
            "Consider leadership roles that align with your collaborative style"
        ],
        'resilient_achiever': [
            "Channel your persistence into long-term goal achievement",
            "Practice stress management techniques to maintain resilience"
        ],
        'creative_innovator': [
            "Explore creative problem-solving opportunities",
            "Balance innovation with practical implementation"
        ],
        'team_harmony_specialist': [
            "Develop assertiveness skills while maintaining harmony",
            "Take on collaborative project coordination roles"
        ],
        'disciplined_individualist': [
            "Strengthen collaboration skills for team environments",
            "Practice active listening and empathy building"
        ],
        'social_navigator': [
            "Leverage your social skills in networking opportunities",
            "Work on sustaining focus during independent tasks"
        ],
        'emotionally_developing': [
            "Focus on building emotional regulation techniques",
            "Practice mindfulness and self-awareness exercises"
        ]
    }

    recommendations.extend(archetype_recs.get(archetype, []))

    # Weakness-specific recommendations
    for weakness in weaknesses:
        if 'emotional_regulation' in weakness:
            recommendations.append("Practice daily mindfulness or meditation")
        elif 'task_performance' in weakness:
            recommendations.append("Work on time management and goal-setting skills")
        elif 'collaboration' in weakness:
            recommendations.append("Engage in team-building activities")
        elif 'open_mindedness' in weakness:
            recommendations.append("Explore new perspectives and creative activities")
        elif 'engagement' in weakness:
            recommendations.append("Practice assertiveness and active participation")

    return recommendations[:5]  # Return top 5


def generate_growth_insights(deltas: Dict[str, float], trajectory: str,
                             improvement_rate: float) -> List[str]:
    """Generate insights based on growth metrics"""
    insights = []

    if trajectory == 'improving':
        insights.append(f"Excellent progress! You're improving at {abs(improvement_rate):.1f}% overall.")

        # Find best improving domain
        best_domain = max(deltas.items(), key=lambda x: x[1])
        insights.append(f"Strongest growth in {best_domain[0].replace('domain_', '').replace('_', ' ').title()}")

    elif trajectory == 'declining':
        insights.append(f"Attention needed: scores have declined by {abs(improvement_rate):.1f}%")

        # Find most declining domain
        worst_domain = min(deltas.items(), key=lambda x: x[1])
        insights.append(f"Focus on improving {worst_domain[0].replace('domain_', '').replace('_', ' ').title()}")

    else:
        insights.append("Your scores are stable. Consider challenging yourself with new areas.")

    return insights


def generate_adaptive_justification(strength_shifts: List[str], weakness_shifts: List[str],
                                    completed_domains: set, status: str) -> str:
    """Generate justification for profile updates"""
    parts = []

    if status == "profile_improved":
        parts.append(f"Your profile has improved based on {len(strength_shifts)} new strength(s).")
    elif status == "attention_needed":
        parts.append(f"New areas requiring attention have been identified: {len(weakness_shifts)} weakness shift(s).")
    else:
        parts.append("Your profile remains stable with consistent performance.")

    if completed_domains:
        parts.append(
            f"You've completed lessons in {len(completed_domains)} domain(s), which is reflected in your updated scores.")

    return " ".join(parts)


def recommend_next_lessons(weaknesses: List[str], completed: set) -> List[str]:
    """Recommend next lessons based on weaknesses"""
    lesson_map = {
        'domain_emotional_regulation': "Stress Management Fundamentals",
        'domain_task_performance': "Goal Setting and Time Management",
        'domain_collaboration': "Effective Teamwork Strategies",
        'domain_open_mindedness': "Creative Thinking Workshop",
        'domain_engagement_with_others': "Assertiveness Training"
    }

    recommendations = []
    for weakness in weaknesses:
        if weakness not in completed:
            lesson = lesson_map.get(weakness, f"Advanced {weakness.replace('domain_', '').title()}")
            recommendations.append(lesson)

    return recommendations[:3]  # Top 3


## ============================================================================
## RUN SERVER
## ============================================================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "api:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )
