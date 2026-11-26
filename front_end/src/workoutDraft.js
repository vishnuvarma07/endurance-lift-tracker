// Helpers for saving an unfinished workout in localStorage.

// Shape of a blank draft: entered weights/reps, per-exercise set counts, the add-exercise form,
// and the ID of a save that hasn't been confirmed yet.
export const emptyWorkoutDraft = () => ({ setData: {}, setCounts: {}, newExerciseName: "", targetSets: "", submissionId: "" });

/**
 * Random version 4 UUID that identifies one workout save. Built on
 * getRandomValues because crypto.randomUUID is missing on non-HTTPS pages,
 * such as testing on a phone over the local network.
 */
export function createSubmissionId() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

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
            targetSets: typeof value.targetSets === 'number' || typeof value.targetSets === 'string' ? value.targetSets : '',
            submissionId: typeof value.submissionId === 'string' ? value.submissionId : ''
        };
    } catch {
        return emptyWorkoutDraft();
    }
}
