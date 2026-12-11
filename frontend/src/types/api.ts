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
