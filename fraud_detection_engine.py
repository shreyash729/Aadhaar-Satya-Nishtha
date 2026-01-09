import pandas as pd
import numpy as np
import glob
import os
import logging
from pathlib import Path
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from config import (
    PATH_ENROLMENT, PATH_DEMOGRAPHIC, PATH_BIOMETRIC,
    DATE_FORMAT, ENCODING, CHUNK_SIZE, OUTPUT_FILENAME,
    ROLLING_WINDOW_DAYS, COMPLIANCE_WINDOW_DAYS,
    PETER_PAN_THRESHOLD_MULTIPLIER, PETER_PAN_MIN_VOLUME, PETER_PAN_RISK_SCORE, PETER_PAN_DESCRIPTION,
    SLEEPER_MIN_POPULATION, SLEEPER_RELATIVE_COMPLIANCE_THRESHOLD, SLEEPER_RISK_SCORE, SLEEPER_DESCRIPTION,
    WASHING_POPULATION_UPDATE_RATIO, WASHING_MIN_VOLUME, WASHING_RISK_SCORE, WASHING_DESCRIPTION,
    GHOST_ADULT_SPIKE_MULTIPLIER, GHOST_ADULT_MIN_VOLUME, GHOST_ADULT_SPIKE_SCORE, 
    GHOST_ADULT_CRITICAL_SCORE, GHOST_ADULT_CRITICAL_UPDATE_THRESHOLD, GHOST_ADULT_DESCRIPTION,
    ML_N_ESTIMATORS, ML_CONTAMINATION, ML_RANDOM_STATE, ML_RISK_SCORE, ML_DESCRIPTION, ML_ENABLED,
    LOG_LEVEL, LOG_FILE
)

# ==========================================
# LOGGING SETUP
# ==========================================
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ==========================================
# 1. DATA LOADING & VALIDATION
# ==========================================

def validate_dataframe(df, required_columns, source_name):
    """
    Validates that a DataFrame has all required columns.
    Raises ValueError if columns are missing.
    """
    missing_cols = [col for col in required_columns if col not in df.columns]
    if missing_cols:
        raise ValueError(f"{source_name}: Missing required columns: {missing_cols}")
    logger.info(f"✓ {source_name} validation passed")
    return df

def load_and_merge_data(folder_path, required_columns=None):
    """
    Reads all CSV files in a folder and merges them into a single DataFrame.
    Includes error handling and data validation.
    """
    try:
        all_files = glob.glob(os.path.join(folder_path, "*.csv"))
        
        if not all_files:
            logger.warning(f"⚠️ No files found in {folder_path}")
            return pd.DataFrame()
        
        logger.info(f"Loading {len(all_files)} files from {folder_path}...")
        
        # Read and concatenate all CSV files
        df_list = []
        for f in all_files:
            try:
                df_chunk = pd.read_csv(f, encoding=ENCODING)
                df_list.append(df_chunk)
                logger.debug(f"  ✓ Loaded {Path(f).name} ({len(df_chunk)} rows)")
            except Exception as e:
                logger.error(f"  ✗ Failed to load {Path(f).name}: {str(e)}")
                continue
        
        if not df_list:
            logger.error(f"No valid CSV files could be loaded from {folder_path}")
            return pd.DataFrame()
        
        combined_df = pd.concat(df_list, ignore_index=True)
        logger.info(f"✓ Merged {len(all_files)} files: {len(combined_df)} total rows")
        
        # Standardize Date Format
        if 'date' in combined_df.columns:
            try:
                combined_df['date'] = pd.to_datetime(
                    combined_df['date'], 
                    format=DATE_FORMAT, 
                    errors='coerce'
                )
                invalid_dates = combined_df['date'].isna().sum()
                if invalid_dates > 0:
                    logger.warning(f"  ⚠️ {invalid_dates} rows with invalid date format (set to NaT)")
            except Exception as e:
                logger.error(f"Date conversion failed: {str(e)}")
        
        # Fill NaNs with 0 for numerical columns only
        numeric_cols = combined_df.select_dtypes(include=[np.number]).columns
        combined_df[numeric_cols] = combined_df[numeric_cols].fillna(0)
        
        # Validate required columns if specified
        if required_columns:
            combined_df = validate_dataframe(combined_df, required_columns, folder_path)
        
        return combined_df
        
    except Exception as e:
        logger.error(f"Critical error loading data from {folder_path}: {str(e)}")
        return pd.DataFrame()

# ==========================================
# 2. FRAUD DETECTION MODULES
# ==========================================

def run_peter_pan_detector(df_enrolment):
    """
    Module 1: Child Enrollment Anomaly (Age Misrepresentation)
    
    Detects Adults enrolling as Children (0-5) to bypass biometrics.
    Uses rolling 30-day window for time consistency.
    
    Logic: 30-day rolling PIN ratio > 3x district baseline
    """
    try:
        logger.info(f"Running Module 1: {PETER_PAN_DESCRIPTION}...")
        
        if df_enrolment.empty:
            logger.warning("Module 1: Empty dataframe, skipping")
            return pd.DataFrame()
        
        # IMPROVEMENT: Create 30-day rolling aggregates for temporal consistency
        df_copy = df_enrolment.copy().sort_values('date')
        
        # Create rolling sum per PIN over 30-day window
        df_copy['age_0_5_rolling'] = (
            df_copy.groupby('pincode')['age_0_5']
            .rolling(window=f'{ROLLING_WINDOW_DAYS}D', on='date', min_periods=1)
            .sum()
            .reset_index(drop=True)
        )
        
        df_copy['age_18_greater_rolling'] = (
            df_copy.groupby('pincode')['age_18_greater']
            .rolling(window=f'{ROLLING_WINDOW_DAYS}D', on='date', min_periods=1)
            .sum()
            .reset_index(drop=True)
        )
        
        # Calculate District Averages (also rolling for consistency)
        district_stats = df_copy.groupby('district').agg({
            'age_0_5_rolling': 'mean',
            'age_18_greater_rolling': 'mean'
        }).reset_index()
        
        district_stats['district_child_ratio'] = (
            district_stats['age_0_5_rolling'] / 
            (district_stats['age_18_greater_rolling'] + 1)
        )
        
        # Merge District stats back
        df = df_copy.merge(district_stats[['district', 'district_child_ratio']], on='district', how='left')
        
        # Calculate Local PIN Ratio
        df['local_child_ratio'] = df['age_0_5_rolling'] / (df['age_18_greater_rolling'] + 1)
        
        # FLAG LOGIC: Ratio-based detection with rolling windows
        anomalies = df[
            (df['local_child_ratio'] > df['district_child_ratio'] * PETER_PAN_THRESHOLD_MULTIPLIER) & 
            (df['age_0_5_rolling'] > PETER_PAN_MIN_VOLUME)
        ].copy()
        
        anomalies['Risk_Type'] = PETER_PAN_DESCRIPTION
        anomalies['Risk_Score'] = PETER_PAN_RISK_SCORE
        anomalies['Reason'] = "Child enrollment rate 3x+ higher than district average over 30-day period."
        
        logger.info(f"  >> Found {len(anomalies)} anomalies")
        return anomalies[['date', 'state', 'district', 'pincode', 'Risk_Type', 'Risk_Score', 'Reason']]
        
    except Exception as e:
        logger.error(f"Module 1 error: {str(e)}")
        return pd.DataFrame()

def run_sleeper_detector(df_enrolment, df_biometric):
    """
    Module 2: Biometric Update Non-Compliance Cluster
    
    Detects High child enrollment with near-zero biometric compliance.
    Uses RELATIVE compliance (vs district) to auto-adjust for access issues.
    
    Logic: PIN compliance < 30% of district compliance AND significant population
    """
    try:
        logger.info(f"Running Module 2: {SLEEPER_DESCRIPTION}...")
        
        if df_enrolment.empty or df_biometric.empty:
            logger.warning("Module 2: Empty dataframe(s), skipping")
            return pd.DataFrame()
        
        # Aggregate data by PIN to ensure matching granularity
        enrol_agg = df_enrolment.groupby(['state', 'district', 'pincode'])['age_5_17'].sum().reset_index()
        bio_agg = df_biometric.groupby(['state', 'district', 'pincode'])['bio_age_5_17'].sum().reset_index()
        
        merged = pd.merge(enrol_agg, bio_agg, on=['state', 'district', 'pincode'], how='inner')
        
        # Calculate compliance rates
        merged['pin_compliance_rate'] = merged['bio_age_5_17'] / (merged['age_5_17'] + 1)
        
        # IMPROVEMENT: Calculate district baseline compliance
        district_compliance = merged.groupby('district')['pin_compliance_rate'].median().reset_index()
        district_compliance.columns = ['district', 'district_compliance_median']
        
        # Merge district baseline
        merged = pd.merge(merged, district_compliance, on='district', how='left')
        
        # IMPROVEMENT: Relative compliance flag
        # PIN compliance < 30% of district = 3+ times worse than baseline
        anomalies = merged[
            (merged['age_5_17'] > SLEEPER_MIN_POPULATION) &
            (merged['pin_compliance_rate'] < (merged['district_compliance_median'] * SLEEPER_RELATIVE_COMPLIANCE_THRESHOLD))
        ].copy()
        
        anomalies['Risk_Type'] = SLEEPER_DESCRIPTION
        anomalies['Risk_Score'] = SLEEPER_RISK_SCORE
        anomalies['Reason'] = f"Child population {SLEEPER_MIN_POPULATION}+ with biometric compliance significantly below district baseline."
        anomalies['date'] = pd.Timestamp.now().date()
        
        logger.info(f"  >> Found {len(anomalies)} anomalies")
        return anomalies[['date', 'state', 'district', 'pincode', 'Risk_Type', 'Risk_Score', 'Reason']]
        
    except Exception as e:
        logger.error(f"Module 2 error: {str(e)}")
        return pd.DataFrame()

def run_washing_detector(df_enrolment, df_demographic):
    """
    Module 3: Excessive Demographic Modification Activity
    
    Detects identity churn/washing centers.
    Logic: Demographic updates > 30% of total population in 30 days = logically impossible.
    
    This is NOT about new vs updates, but about velocity of change.
    """
    try:
        logger.info(f"Running Module 3: {WASHING_DESCRIPTION}...")
        
        if df_enrolment.empty or df_demographic.empty:
            logger.warning("Module 3: Empty dataframe(s), skipping")
            return pd.DataFrame()
        
        # IMPROVEMENT: Use total population as denominator
        # Aggregate total population per PIN-date
        enrol_agg = df_enrolment.groupby(['date', 'pincode']).agg({
            'age_0_5': 'sum',
            'age_5_17': 'sum',
            'age_18_greater': 'sum'
        }).reset_index()
        
        enrol_agg['total_population'] = enrol_agg['age_0_5'] + enrol_agg['age_5_17'] + enrol_agg['age_18_greater']
        
        # Get demographic updates
        demo_agg = df_demographic.groupby(['date', 'pincode'])['demo_age_17_'].sum().reset_index()
        
        # Merge
        merged = pd.merge(enrol_agg, demo_agg, on=['date', 'pincode'], how='inner')
        
        # IMPROVEMENT: Calculate update ratio vs total population
        merged['update_population_ratio'] = merged['demo_age_17_'] / (merged['total_population'] + 1)
        
        # FLAG LOGIC: Updates > 30% of population = impossible (everyone changing data simultaneously)
        anomalies = merged[
            (merged['update_population_ratio'] > WASHING_POPULATION_UPDATE_RATIO) &
            (merged['demo_age_17_'] > WASHING_MIN_VOLUME)
        ].copy()
        
        # Fetch state/district using pincode lookup
        pin_map = df_enrolment[['pincode', 'state', 'district']].drop_duplicates('pincode')
        anomalies = pd.merge(anomalies, pin_map, on='pincode', how='left')
        
        anomalies['Risk_Type'] = WASHING_DESCRIPTION
        anomalies['Risk_Score'] = WASHING_RISK_SCORE
        anomalies['Reason'] = f"Demographic modifications in {WASHING_POPULATION_UPDATE_RATIO*100:.0f}%+ of population within a month."
        
        logger.info(f"  >> Found {len(anomalies)} anomalies")
        return anomalies[['date', 'state', 'district', 'pincode', 'Risk_Type', 'Risk_Score', 'Reason']]
        
    except Exception as e:
        logger.error(f"Module 3 error: {str(e)}")
        return pd.DataFrame()

def run_ghost_adult_detector(df_enrolment, df_demographic):
    """
    Module 4: Abnormal Adult Enrollment Spike
    
    Detects sudden spikes in adult enrollment (possible illegal entry).
    Uses MEDIAN (robust to outliers) instead of mean.
    
    Logic: Spike > 10x district median + immediate demographic updates = critical
    """
    try:
        logger.info(f"Running Module 4: {GHOST_ADULT_DESCRIPTION}...")
        
        if df_enrolment.empty or df_demographic.empty:
            logger.warning("Module 4: Empty dataframe(s), skipping")
            return pd.DataFrame()
        
        # IMPROVEMENT: Use median (robust to outliers) instead of mean
        district_medians = df_enrolment.groupby('district')['age_18_greater'].median().reset_index()
        district_medians.rename(columns={'age_18_greater': 'district_median_18_plus'}, inplace=True)
        
        merged = pd.merge(df_enrolment, district_medians, on='district', how='left')
        
        # Identify Enrolment Spikes
        spikes = merged[
            (merged['age_18_greater'] > merged['district_median_18_plus'] * GHOST_ADULT_SPIKE_MULTIPLIER) & 
            (merged['age_18_greater'] > GHOST_ADULT_MIN_VOLUME)
        ].copy()
        
        if spikes.empty:
            logger.info("  >> No spikes detected")
            return pd.DataFrame()
        
        # Correlate with Demographic Updates (double-tap verification)
        d2_subset = df_demographic[['date', 'pincode', 'demo_age_17_']]
        final_anomalies = pd.merge(spikes, d2_subset, on=['date', 'pincode'], how='left')
        final_anomalies['demo_age_17_'] = final_anomalies['demo_age_17_'].fillna(0)
        
        # FLAG LOGIC: Calculate risk based on correlation with updates
        def calc_risk(row):
            if row['demo_age_17_'] > GHOST_ADULT_CRITICAL_UPDATE_THRESHOLD:
                return GHOST_ADULT_CRITICAL_SCORE, "CRITICAL: Adult enrollment spike with immediate demographic modifications"
            return GHOST_ADULT_SPIKE_SCORE, "HIGH: Abnormal adult enrollment spike detected (10x+ district median)"

        final_anomalies[['Risk_Score', 'Reason']] = final_anomalies.apply(
            lambda row: pd.Series(calc_risk(row)), axis=1
        )
        
        final_anomalies['Risk_Type'] = GHOST_ADULT_DESCRIPTION
        
        logger.info(f"  >> Found {len(final_anomalies)} anomalies")
        return final_anomalies[['date', 'state', 'district', 'pincode', 'Risk_Type', 'Risk_Score', 'Reason']]
        
    except Exception as e:
        logger.error(f"Module 4 error: {str(e)}")
        return pd.DataFrame()

def run_ml_anomaly_prediction(df_enrolment):
    """
    Module 5: Statistical Pattern Deviation (AI-Assisted)
    
    Uses Isolation Forest on normalized ratios to avoid high-population bias.
    Finds 'Unknown Unknowns' - patterns we didn't write explicit rules for.
    
    IMPROVEMENT: Uses ratios (age_0_5/total, age_18+/total) instead of raw counts
    """
    try:
        logger.info(f"Running Module 5: {ML_DESCRIPTION}...")
        
        if df_enrolment.empty:
            logger.warning("Module 5: Empty dataframe, skipping")
            return pd.DataFrame()
        
        # IMPROVEMENT: Normalize to ratios instead of raw counts
        # This prevents the model from just flagging high-population areas
        df_copy = df_enrolment.copy()
        
        # Calculate total population per row
        df_copy['total_pop'] = df_copy['age_0_5'] + df_copy['age_5_17'] + df_copy['age_18_greater']
        
        # Avoid division by zero
        df_copy['total_pop'] = df_copy['total_pop'].replace(0, 1)
        
        # Create ratio features
        features = pd.DataFrame({
            'ratio_0_5': df_copy['age_0_5'] / df_copy['total_pop'],
            'ratio_5_17': df_copy['age_5_17'] / df_copy['total_pop'],
            'ratio_18_plus': df_copy['age_18_greater'] / df_copy['total_pop']
        })
        
        features = features.fillna(0)
        
        if len(features) < 10:
            logger.warning("Module 5: Insufficient data for ML model")
            return pd.DataFrame()
        
        # Standardization
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(features)
        
        # Train Model
        model = IsolationForest(
            n_estimators=ML_N_ESTIMATORS,
            contamination=ML_CONTAMINATION,
            random_state=ML_RANDOM_STATE
        )
        model.fit(X_scaled)
        
        # Predict
        df_enrolment['ml_prediction'] = model.predict(X_scaled)
        
        # Filter only the anomalies (-1)
        ml_anomalies = df_enrolment[df_enrolment['ml_prediction'] == -1].copy()
        
        ml_anomalies['Risk_Type'] = ML_DESCRIPTION
        ml_anomalies['Risk_Score'] = ML_RISK_SCORE
        ml_anomalies['Reason'] = "Age distribution pattern deviates significantly from statistical norms."
        
        logger.info(f"  >> AI Model found {len(ml_anomalies)} hidden anomalies")
        return ml_anomalies[['date', 'state', 'district', 'pincode', 'Risk_Type', 'Risk_Score', 'Reason']]
        
    except ImportError:
        logger.error("sklearn not installed. Module 5 skipped. Install: pip install scikit-learn")
        return pd.DataFrame()
    except Exception as e:
        logger.error(f"Module 5 error: {str(e)}")
        return pd.DataFrame()

def deduplicate_anomalies(all_anomalies):
    """
    Removes duplicate anomalies flagged by multiple modules.
    Keeps the highest risk score for each unique incident.
    """
    if all_anomalies.empty:
        return all_anomalies
    
    # Group by date, state, district, pincode and keep the highest risk score
    deduped = all_anomalies.sort_values('Risk_Score', ascending=False).drop_duplicates(
        subset=['date', 'state', 'district', 'pincode'],
        keep='first'
    )
    
    removed = len(all_anomalies) - len(deduped)
    if removed > 0:
        logger.info(f"Deduplicated {removed} duplicate anomalies")
    
    return deduped

# ==========================================
# 4. MAIN EXECUTION FLOW
# ==========================================

def main():
    logger.info("=" * 60)
    logger.info("🚀 STARTING AADHAAR SATYA-NISHTHA ENGINE")
    logger.info("=" * 60)
    
    try:
        # 1. Load Data with validation
        logger.info("\n[1/3] Loading and validating data...")
        df_enrol = load_and_merge_data(
            PATH_ENROLMENT,
            required_columns=['date', 'state', 'district', 'pincode', 'age_0_5', 'age_5_17', 'age_18_greater']
        )
        df_demo = load_and_merge_data(
            PATH_DEMOGRAPHIC,
            required_columns=['date', 'pincode', 'demo_age_17_']
        )
        df_bio = load_and_merge_data(
            PATH_BIOMETRIC,
            required_columns=['state', 'district', 'pincode', 'bio_age_5_17']
        )
        
        if df_enrol.empty:
            logger.critical("CRITICAL ERROR: Enrolment data missing. Exiting.")
            return False

        # 2. Run Detectors
        logger.info("\n[2/3] Running fraud detection modules...")
        anomalies_1 = run_peter_pan_detector(df_enrol)
        anomalies_2 = run_sleeper_detector(df_enrol, df_bio)
        anomalies_3 = run_washing_detector(df_enrol, df_demo)
        anomalies_4 = run_ghost_adult_detector(df_enrol, df_demo)
        
        anomalies_5 = run_ml_anomaly_prediction(df_enrol) if ML_ENABLED else pd.DataFrame()
        
        # 3. Aggregate & Deduplicate Results
        logger.info("\n[3/3] Aggregating results...")
        all_anomalies = pd.concat(
            [anomalies_1, anomalies_2, anomalies_3, anomalies_4, anomalies_5],
            ignore_index=True
        )
        
        if all_anomalies.empty:
            logger.info("✅ No anomalies detected. System is clean.")
            return True
        
        # Deduplicate
        all_anomalies = deduplicate_anomalies(all_anomalies)
        
        # Sort by Risk Score (Highest Priority First)
        all_anomalies = all_anomalies.sort_values(by='Risk_Score', ascending=False)
        
        # Generate Report
        logger.info("=" * 60)
        logger.info("⚠️  ANOMALY REPORT GENERATED")
        logger.info("=" * 60)
        logger.info(f"Total Flags: {len(all_anomalies)}")
        logger.info(f"Critical (Score >= 80): {len(all_anomalies[all_anomalies['Risk_Score'] >= 80])}")
        logger.info(f"Warning (Score >= 50): {len(all_anomalies[all_anomalies['Risk_Score'] >= 50])}")
        
        # Save to CSV
        all_anomalies.to_csv(OUTPUT_FILENAME, index=False)
        logger.info(f"✓ Report saved to: {OUTPUT_FILENAME}")
        
        # Top 5 Preview
        logger.info("\nTOP 5 CRITICAL ALERTS:")
        preview = all_anomalies[['Risk_Score', 'Risk_Type', 'state', 'district', 'pincode']].head(5)
        logger.info(f"\n{preview.to_string()}")
        
        return True
        
    except Exception as e:
        logger.critical(f"Fatal error in main execution: {str(e)}", exc_info=True)
        return False

if __name__ == "__main__":
    success = main()
    logger.info("\n" + "=" * 60)
    if success:
        logger.info("✓ Engine execution completed successfully")
    else:
        logger.error("✗ Engine execution failed")
    logger.info("=" * 60)