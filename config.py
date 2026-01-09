# ==========================================
# CONFIGURATION: Aadhaar Satya-Nishtha System
# ==========================================
# Centralized configuration for fraud detection parameters
# Competition-grade refinements for accuracy and explainability

# --- DATA PATHS ---
PATH_ENROLMENT = "Datasets/api_data_aadhar_enrolment/"
PATH_DEMOGRAPHIC = "Datasets/api_data_aadhar_demographic/"
PATH_BIOMETRIC = "Datasets/api_data_aadhar_biometric/"

# --- DATA LOADING ---
DATE_FORMAT = '%d-%m-%Y'
ENCODING = 'utf-8'
CHUNK_SIZE = 50000

# --- ROLLING WINDOW AGGREGATION ---
ROLLING_WINDOW_DAYS = 30  # Module 1: 30-day rolling window for consistency
COMPLIANCE_WINDOW_DAYS = 30  # Module 2: 30-day period for compliance calculation

# --- MODULE 1: CHILD ENROLLMENT ANOMALY (Age Misrepresentation) ---
PETER_PAN_THRESHOLD_MULTIPLIER = 3.0  # PIN ratio > 3x district baseline
PETER_PAN_MIN_VOLUME = 10  # Minimum 0-5 enrollments to flag
PETER_PAN_RISK_SCORE = 40
PETER_PAN_DESCRIPTION = "Child Enrollment Anomaly (Possible Age Misrepresentation)"

# --- MODULE 2: BIOMETRIC UPDATE NON-COMPLIANCE CLUSTER ---
# Relative compliance: PIN compliance < (district compliance × 0.3)
# Meaning: PIN is 3+ times worse than district average
SLEEPER_MIN_POPULATION = 50  # Minimum child population to consider
SLEEPER_RELATIVE_COMPLIANCE_THRESHOLD = 0.3  # PIN < 30% of district compliance
SLEEPER_RISK_SCORE = 60
SLEEPER_DESCRIPTION = "Biometric Update Non-Compliance Cluster"

# --- MODULE 3: EXCESSIVE DEMOGRAPHIC MODIFICATION ACTIVITY ---
# Flag when: demographic_updates > 30% of total population in 30 days
# Logically impossible behavior (everyone changing ID attributes simultaneously)
WASHING_POPULATION_UPDATE_RATIO = 0.30  # 30% of population updated in a month = impossible
WASHING_MIN_VOLUME = 20  # Minimum absolute updates to flag
WASHING_RISK_SCORE = 50
WASHING_DESCRIPTION = "Excessive Demographic Modification Activity"

# --- MODULE 4: ABNORMAL ADULT ENROLLMENT SPIKE ---
# Use median (not mean) to avoid outlier skew
GHOST_ADULT_SPIKE_MULTIPLIER = 10.0  # Spike > 10x district median
GHOST_ADULT_MIN_VOLUME = 10  # Minimum adult enrollment to consider
GHOST_ADULT_SPIKE_SCORE = 80  # High risk - enrollment spike detected
GHOST_ADULT_CRITICAL_SCORE = 100  # Critical - spike + immediate demographic updates
GHOST_ADULT_CRITICAL_UPDATE_THRESHOLD = 5  # Updates to trigger critical flag
GHOST_ADULT_DESCRIPTION = "Abnormal Adult Enrollment Spike"

# --- MODULE 5: STATISTICAL PATTERN DEVIATION (AI-Assisted) ---
# Uses normalized ratios instead of raw counts
ML_N_ESTIMATORS = 100
ML_CONTAMINATION = 0.01  # Expected anomaly ratio (1%)
ML_RANDOM_STATE = 42  # For reproducibility
ML_RISK_SCORE = 75
ML_DESCRIPTION = "Statistical Pattern Deviation (AI-Assisted)"
ML_ENABLED = True

# --- OUTPUT ---
OUTPUT_FILENAME = "Aadhaar_Integrity_Report.csv"

# --- LOGGING ---
LOG_LEVEL = "INFO"
LOG_FILE = "fraud_detection.log"

# --- DASHBOARD ---
DASHBOARD_MAX_ROWS = 1000
CRITICAL_SCORE_THRESHOLD = 80  # Risk score for critical confidence
WARNING_SCORE_THRESHOLD = 50  # Risk score for medium confidence
LOW_RISK_THRESHOLD = 30  # Risk score for low confidence

# --- CONFIDENCE BANDS ---
CONFIDENCE_LABELS = {
    'high': (80, 100),      # High confidence anomaly
    'medium': (50, 79),     # Medium confidence anomaly
    'low': (0, 49)          # Low confidence anomaly
}

# --- SCORING EXPLANATION ---
RISK_SCORE_EXPLANATION = """
Risk Score (0-100) = Confidence × Potential National Impact

- 80-100: HIGH CONFIDENCE - Multiple correlated indicators detected
- 50-79: MEDIUM CONFIDENCE - Significant statistical deviation observed
- 0-49: LOW CONFIDENCE - Minor anomalies, requires investigation

Risk Score is NOT a guilt indicator.
It indicates strength of statistical evidence requiring verification.
"""

