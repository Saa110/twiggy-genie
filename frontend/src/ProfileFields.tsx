import type { Account } from "./api";

export const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
const DIETS = [
  ["veg", "Vegetarian"],
  ["eggetarian", "Vegetarian + egg"],
  ["jain", "Jain"],
  ["nonveg", "Non-vegetarian"],
];
const ALLERGENS = [
  ["dairy", "Dairy"],
  ["gluten", "Gluten"],
  ["soy", "Soy"],
  ["peanut", "Peanut"],
  ["tree_nut", "Tree nuts"],
  ["egg", "Egg"],
  ["shellfish", "Shellfish"],
];

export type ProfileValues = Pick<Account, "diet" | "city" | "allergens" | "budget" | "address">;

export function ProfileFields(props: {
  value: ProfileValues;
  onChange: (value: ProfileValues) => void;
}) {
  const { value, onChange } = props;
  const set = (change: Partial<ProfileValues>) => onChange({ ...value, ...change });
  return (
    <>
      <div className="row">
        <label>
          Diet
          <select value={value.diet} onChange={(e) => set({ diet: e.target.value })}>
            {DIETS.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          City
          <select value={value.city} onChange={(e) => set({ city: e.target.value })}>
            {CITIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
      </div>
      <fieldset>
        <legend>Allergies</legend>
        <div className="chips">
          {ALLERGENS.map(([id, name]) => {
            const on = value.allergens.includes(id);
            return (
              <label key={id} className={on ? "chip on" : "chip"}>
                <input
                  type="checkbox"
                  checked={on}
                  onChange={() =>
                    set({
                      allergens: on
                        ? value.allergens.filter((a) => a !== id)
                        : [...value.allergens, id],
                    })
                  }
                />
                {name}
              </label>
            );
          })}
        </div>
      </fieldset>
      <label>
        Delivery address
        <input
          value={value.address}
          maxLength={300}
          placeholder="Flat, street, area"
          autoComplete="street-address"
          onChange={(e) => set({ address: e.target.value })}
        />
        <small>Arrival times are measured from the centre of your city.</small>
      </label>
      <label>
        Usual budget per order (₹, optional)
        <input
          type="number"
          min={0}
          max={100000}
          value={value.budget ?? ""}
          onChange={(e) => set({ budget: e.target.value ? Number(e.target.value) : null })}
        />
      </label>
    </>
  );
}
