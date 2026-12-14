import { isAxiosError } from "axios";
import { useState, type FormEvent } from "react";
import axios from "../api/axios";
import { errorMessage } from "../api/errors";
import type { Profile, ProfileUpdate } from "../types/api";

type Props = { profile: Profile; onSaved: (p: Profile) => void };
type Field = "birth_date" | "sex" | "height_cm" | "weight_kg";

const today = () => new Date().toISOString().slice(0, 10);
const str = (v: number | string | null) => (v === null ? "" : String(v));

// What the form shows for a profile. Weight is only the patient's own entry: a weight from the
// lab record is shown as a hint, not as a value they typed.
function fromProfile(p: Profile): Record<Field, string> {
   return {
      birth_date: p.birth_date ?? "",
      sex: p.sex === "female" || p.sex === "male" ? p.sex : "",
      height_cm: str(p.height_cm),
      weight_kg: p.weight_source === "profile" ? str(p.weight_kg) : "",
   };
}

// Height, weight, date of birth and sex for the fitness estimate, saved with PATCH /me. Only
// the fields that changed are sent; an emptied field is sent as null, which clears the
// patient's entry (weight then comes from the latest lab result again).
const BodyForm = ({ profile, onSaved }: Props) => {
   const [values, setValues] = useState(() => fromProfile(profile));
   const [fieldErrors, setFieldErrors] = useState<Partial<Record<Field, string>>>({});
   const [error, setError] = useState<string | null>(null);
   const [saved, setSaved] = useState(false);
   const [saving, setSaving] = useState(false);

   const original = fromProfile(profile);

   function set(field: Field, value: string) {
      setValues((v) => ({ ...v, [field]: value }));
      setSaved(false);
   }

   async function submit(e: FormEvent) {
      e.preventDefault();
      setError(null);
      setFieldErrors({});
      setSaved(false);
      const changes: ProfileUpdate = {};
      if (values.birth_date !== original.birth_date) changes.birth_date = values.birth_date || null;
      if (values.sex !== original.sex) changes.sex = (values.sex || null) as ProfileUpdate["sex"];
      if (values.height_cm !== original.height_cm) changes.height_cm = values.height_cm ? Number(values.height_cm) : null;
      if (values.weight_kg !== original.weight_kg) changes.weight_kg = values.weight_kg ? Number(values.weight_kg) : null;
      if (Object.keys(changes).length === 0) {
         setSaved(true);
         return;
      }
      setSaving(true);
      try {
         const r = await axios.patch<Profile>("/me", changes);
         onSaved(r.data);
         setValues(fromProfile(r.data)); // a cleared field shows what the record says now
         setSaved(true);
      } catch (err) {
         // A 422 lists each invalid field: show the message next to it.
         const details = isAxiosError(err) ? err.response?.data?.error?.details : undefined;
         if (Array.isArray(details) && details.length > 0) {
            const byField: Partial<Record<Field, string>> = {};
            for (const d of details) byField[d.field as Field] = d.message;
            setFieldErrors(byField);
         }
         setError(errorMessage(err));
      } finally {
         setSaving(false);
      }
   }

   const labWeight = profile.weight_source === "lab_record" ? profile.weight_kg : null;

   return (
      <form className="card body-form" onSubmit={submit} noValidate>
         <h2 id="body">Details for the fitness estimate</h2>
         <p className="muted small">
            The fitness estimate on the Live page needs your age, sex, height and weight (for BMI). They stay in
            your account, and you can change or clear them any time.
         </p>
         {error && <p className="form-error" role="alert">{error}</p>}
         <div className="body-fields">
            <label>
               Date of birth
               <input type="date" value={values.birth_date} max={today()} min="1900-01-02"
                  onChange={(e) => set("birth_date", e.target.value)} aria-invalid={!!fieldErrors.birth_date} />
               {fieldErrors.birth_date && <span className="field-error">{fieldErrors.birth_date}</span>}
            </label>
            <label>
               Sex
               <select value={values.sex} onChange={(e) => set("sex", e.target.value)} aria-invalid={!!fieldErrors.sex}>
                  <option value="">Not set</option>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
               </select>
               <span className="field-hint">The fitness dataset records only these two.</span>
               {fieldErrors.sex && <span className="field-error">{fieldErrors.sex}</span>}
            </label>
            <label>
               Height (cm)
               <input type="number" inputMode="decimal" min={100} max={250} step={0.1} value={values.height_cm}
                  placeholder="for example 172" onChange={(e) => set("height_cm", e.target.value)}
                  aria-invalid={!!fieldErrors.height_cm} />
               {fieldErrors.height_cm && <span className="field-error">{fieldErrors.height_cm}</span>}
            </label>
            <label>
               Weight (kg)
               <input type="number" inputMode="decimal" min={25} max={300} step={0.1} value={values.weight_kg}
                  placeholder={labWeight !== null ? `${labWeight} from your lab result` : "for example 70"}
                  onChange={(e) => set("weight_kg", e.target.value)} aria-invalid={!!fieldErrors.weight_kg} />
               {labWeight !== null && values.weight_kg === "" && (
                  <span className="field-hint">
                     Empty: we use {labWeight} kg from your lab result{profile.weight_date ? ` of ${profile.weight_date}` : ""}.
                  </span>
               )}
               {fieldErrors.weight_kg && <span className="field-error">{fieldErrors.weight_kg}</span>}
            </label>
         </div>
         <div className="actions">
            <button className="primary-cta" type="submit" disabled={saving}>{saving ? "Saving…" : "Save details"}</button>
            {saved && <span className="tag" role="status">Saved</span>}
         </div>
      </form>
   );
};
export default BodyForm;
