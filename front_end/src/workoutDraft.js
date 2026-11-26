// Helpers for saving an unfinished workout in localStorage.

// Shape of a blank draft: entered weights/reps, per-exercise set counts, and the add-exercise form.
export const emptyWorkoutDraft = () => ({ setData: {}, setCounts: {}, newExerciseName: "", targetSets: "" });

/**
 * Build the localStorage key for a draft: one slot per user, split, and day.
 * The user id comes from the JWT's `sub` claim (decoded here, not verified;
 * it only namespaces local data). Returns null if the token can't be read.
 */
export function workoutDraftKey(token, splitId, dayId) {
    try {
        // JWT payloads are base64url; convert to standard base64 before atob().
        const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
        const { sub } = JSON.parse(atob(payload));
        if (sub == null) return null;
        return `endurance:workout-draft:${encodeURIComponent(sub)}:${splitId}:${dayId}`;
    } catch {
        return null;
    }
}

/**
 * Load a saved draft and validate each field, so that corrupted or outdated
 * data in storage can't crash the page. Any invalid field falls back to its empty value.
 */
export function readWorkoutDraft(storage, key) {
    try {
        const value = JSON.parse(storage.getItem(key));
        if (!value || typeof value !== 'object') return emptyWorkoutDraft();
        return {
            setData: value.setData && typeof value.setData === 'object' && !Array.isArray(value.setData) ? value.setData : {},
            setCounts: Object.fromEntries(Object.entries(value.setCounts ?? {}).filter(([, count]) => Number.isInteger(count) && count > 0)),
            newExerciseName: typeof value.newExerciseName === 'string' ? value.newExerciseName : '',
            targetSets: typeof value.targetSets === 'number' || typeof value.targetSets === 'string' ? value.targetSets : ''
        };
    } catch {
        return emptyWorkoutDraft();
    }
}
