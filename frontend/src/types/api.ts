// Shapes returned by the backend. The live spec is at http://localhost:8000/docs.

export interface Page<T> {
   items: T[];
   total: number;
   limit: number;
   offset: number;
}

export interface Profile {
   email: string;
   first_name: string;
   last_name: string;
   birth_date: string;
   sex: string;
   zip: string;
   // For the fitness estimate. Weight falls back to the latest body-weight lab result.
   height_cm: number | null;
   weight_kg: number | null;
   weight_source: "profile" | "lab_record" | null;
   weight_date: string | null;
}

export interface ProfileUpdate {
   birth_date?: string | null;
   sex?: "female" | "male" | null;
   height_cm?: number | null;
   weight_kg?: number | null;
}

export interface Observation {
   code: string;
   display_name: string;
   value: number;
   unit: string;
   effective_date: string;
}

export interface ObservationType {
   code: string;
   display_name: string;
   unit: string;
   n_readings: number;
   latest_value: number;
   latest_date: string;
}

export interface Encounter {
   encounter_date: string;
   encounter_type: string;
   reason: string;
   provider_name: string;
}

export interface AccessLogEntry {
   accessed_at: string;
   actor: string;
   resource: string;
}

export interface Exposure {
   status: "ok" | "insufficient_data";
   code: string;
   display_name: string;
   unit: string;
   method: "trapezoid";
   from_date: string | null;
   to_date: string | null;
   n_points: number;
   duration_years: number | null;
   cumulative: number | null;
   cumulative_unit: string;
   time_weighted_average: number | null;
   simple_average: number | null;
}

export interface YearlyAverages {
   status: "ok" | "insufficient_data";
   code: string;
   display_name: string;
   unit: string;
   years: { year: number; time_weighted_average: number; n_readings: number }[];
}

export interface Specialty {
   id: string;
   name: string;
}

export interface Insurance {
   name: string;
   status: "accepts" | "may_accept" | "in_network";
   source: "cms" | "demo";
}

export interface Provider {
   npi: string;
   name: string;
   credential: string;
   specialty: Specialty;
   address: string;
   city: string;
   state: string;
   zip: string;
   phone: string;
   distance_miles: number | null;
   insurance: Insurance[];
}

export interface LiveReading {
   recorded_at: string;
   bpm: number;
   source: "strap" | "simulated";
}

export interface LiveChartPoint {
   recorded_at: string;
   bpm: number;
   segment: number; // points in different segments have a gap between them
   spike_bpm: number | null; // the raw value, if the engine removed it as a sensor spike
}

export interface LiveCurvePoint {
   recorded_at: string;
   bpm: number;
}

export interface LiveRecovery {
   status: "no_exercise" | "in_progress" | "unclear" | "band_moved" | "ok";
   needed_seconds: number;
   peak_at: string | null;
   peak_bpm: number | null;
   seconds_since_peak: number | null;
   peak_at_start: boolean;
   resting_bpm: number | null;
   resting_bpm_se: number | null;
   amplitude_bpm: number | null;
   tau_seconds: number | null;
   tau_seconds_se: number | null;
   hrr60: number | null;
   hrr60_measured: number | null;
   r_squared: number | null;
   rmse: number | null;
   n_points: number | null;
   iterations: number | null;
   curve: LiveCurvePoint[];
   session_saved: boolean; // the shown result is saved to the recovery history
}

export interface LiveSummary {
   status: "ok" | "insufficient_data";
   window_minutes: number;
   n_points: number;
   latest: LiveReading | null;
   duration_minutes: number | null;
   time_weighted_average: number | null;
   simple_average: number | null;
   gap_seconds: number;
   gaps: number;
   spikes_removed: number;
   readings: LiveChartPoint[];
   recovery: LiveRecovery;
}

// ---- fitness estimate from heart-rate recovery (docs/fitness-api.md)

export interface RecoverySession {
   peak_at: string;
   source: "strap" | "simulated" | "demo";
   peak_bpm: number;
   hrr60: number;
   hrr60_kind: "measured" | "curve";
   tau_seconds: number;
   tau_seconds_se: number;
   resting_bpm: number;
   r_squared: number;
   n_readings: number;
   vo2max_estimate: number | null;
   vo2max_low: number | null;
   vo2max_high: number | null;
   model_version: string | null;
}

export interface VO2Estimate {
   vo2max: number;
   low: number;
   high: number;
   level: number;
   unit: string;
   model: "with_recovery" | "non_exercise";
   outside_training_range: string[];
}

export interface Percentile {
   metric: "vo2max" | "hrr60";
   status: "ok" | "too_few_people" | "no_age_band";
   value: number;
   unit: string;
   sex: string;
   age_band: string | null;
   n_people: number | null;
   percentile: number | null;
   bound: "below" | "above" | null;
   caveat: string;
}

export interface Trend {
   status: "ok" | "not_enough_sessions";
   n_sessions: number;
   needed_sessions: number;
   metric: "hrr60";
   unit: string;
   first_at: string | null;
   last_at: string | null;
   hrr60_start: number | null;
   hrr60_end: number | null;
   change_bpm: number | null;
   change_percent: number | null;
   per_week_bpm: number | null;
   per_week_low: number | null;
   per_week_high: number | null;
   direction: "improving" | "declining" | "no_clear_change" | null;
   note: string;
}

export interface Recommendation {
   code: "complete_profile" | "slow_recovery" | "build_fitness" | "improving" | "how_to_test";
   title: string;
   text: string;
   reason: string;
   source: { label: string; url: string } | null;
   link: { label: string; href: string } | null;
}

export interface FitnessAbout {
   model_is_placeholder: boolean;
   model_description: string;
   trained_on: string;
   target: string;
   cv_mae: number;
   cv_mae_sd: number;
   cv_r2: number;
   cv_mae_without_session: number;
   cv_r2_without_session: number;
   interval_level: number;
   interval_coverage: number | null;
   n_tests: number | null;
   n_people: number | null;
   dataset_citation: string;
   dataset_doi: string;
   license_note: string;
   disclaimer: string;
}

export interface Fitness {
   status: "ok" | "missing_profile" | "no_session";
   missing_fields: ("birth_date" | "sex" | "height_cm" | "weight_kg")[];
   profile: {
      age_years: number | null;
      sex: string | null;
      height_cm: number | null;
      weight_kg: number | null;
      weight_source: "profile" | "lab_record" | null;
      bmi: number | null;
   };
   latest_session: RecoverySession | null;
   estimate: VO2Estimate | null;
   estimate_without_session: VO2Estimate | null;
   percentiles: { vo2max: Percentile | null; hrr60: Percentile | null };
   trend: Trend;
   recommendations: Recommendation[];
   about: FitnessAbout;
}
