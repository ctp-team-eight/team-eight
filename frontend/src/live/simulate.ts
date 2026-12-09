// Made-up heart-rate readings for demos without a strap, one per call (once a second).
// The pattern repeats: rest, exercise, then recovery. During recovery the heart rate falls
// exponentially towards rest, which is what the C++ engine fits, so the engine has a real
// recovery to measure. Now and then a reading is a sensor spike, which the engine's Hampel
// filter should remove.

export type SimPhase = "resting" | "exercising" | "recovering";

const REST_BPM = 72;
const EXERCISE_BPM = 135; // where the heart rate heads during exercise
const RISE_TAU_S = 12; // how fast it climbs during exercise
const RECOVERY_TAU_S = 38; // how fast it falls afterwards: the number the engine should find
const REST_S = 20;
const EXERCISE_S = 35;
const RECOVERY_S = 120;
const NOISE_BPM = 1.5;
const SPIKE_CHANCE = 0.015;

// Roughly normal noise: the sum of uniform numbers (central limit theorem).
function noise(sd: number) {
   return (Math.random() + Math.random() + Math.random() - 1.5) * 2 * sd;
}

export function createSimulator() {
   let second = 0;
   let bpm = REST_BPM;
   let peak = REST_BPM;

   return function next(): { bpm: number; phase: SimPhase } {
      const s = second % (REST_S + EXERCISE_S + RECOVERY_S);
      second += 1;
      let phase: SimPhase;
      if (s < REST_S) {
         phase = "resting";
         bpm = REST_BPM;
      } else if (s < REST_S + EXERCISE_S) {
         phase = "exercising";
         bpm += (EXERCISE_BPM - bpm) * (1 - Math.exp(-1 / RISE_TAU_S));
         peak = bpm;
      } else {
         phase = "recovering";
         const t = s - REST_S - EXERCISE_S + 1;
         bpm = REST_BPM + (peak - REST_BPM) * Math.exp(-t / RECOVERY_TAU_S);
      }
      const spike = Math.random() < SPIKE_CHANCE ? 30 + Math.random() * 20 : 0;
      return { bpm: Math.round(bpm + noise(NOISE_BPM) + spike), phase };
   };
}
