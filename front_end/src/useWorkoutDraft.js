import { useRef, useState } from "react";
import { emptyWorkoutDraft, readWorkoutDraft } from "./workoutDraft";

/**
 * React hook that keeps an in-progress workout in state and mirrors every change
 * to localStorage under `key`, so a refresh or closed tab doesn't lose entries.
 *
 * Returns:
 *   draft        - { setData, setCounts, newExerciseName, targetSets }
 *   updateDraft  - (field, valueOrUpdater) => void, like a per-field setState
 *   storageError - message to show when the browser refuses to save (e.g. private mode, quota)
 */

export default function useWorkoutDraft(key) {
    // Lazy initializer: read the saved draft once on mount, falling back to an empty one.
    const [draft, setDraft] = useState(() => {
        try { return key ? readWorkoutDraft(localStorage, key) : emptyWorkoutDraft(); }
        catch { return emptyWorkoutDraft(); }
    });
    // Ref holding the latest draft. Several updateDraft calls in the same tick each
    // build on the previous one instead of on a stale `draft` from the last render.
    const current = useRef(draft);
    const [storageError, setStorageError] = useState("");
    const updateDraft = (field, value) => {
        const next = { ...current.current, [field]: typeof value === "function" ? value(current.current[field]) : value };
        current.current = next;
        setDraft(next);
        // Persist after every change. A missing key means the token could not be
        // decoded, so there is no per-user slot to save into.
        try {
            if (!key) throw new Error("No account key");
            localStorage.setItem(key, JSON.stringify(next));
            setStorageError("");
        } catch {
            setStorageError("Your browser could not save this draft. Keep this page open to avoid losing entries.");
        }
    };
    return { draft, updateDraft, storageError };
}
