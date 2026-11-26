import useWorkoutDraft from "../useWorkoutDraft";
import { createSubmissionId, workoutDraftKey } from "../workoutDraft";
import ExerciseNotes from "../components/ExerciseNotes";
import ExerciseSettings from "../components/ExerciseSettings";
import { useParams } from "react-router-dom";
import { useEffect, useState, useRef } from "react";
import Navbar from "../components/Navbar"
import { collectCompletedSets } from "../workoutSets";
import "./DayPage.css"
const API_URL = import.meta.env.VITE_API_URL;
// Route wrapper for the workout page. `key` makes React remount WorkoutDay (and
// reload its draft) when the user, split, or day changes, so drafts never leak
// between days.
function DayPage() {
    const { splitId, dayId } = useParams();
    const draftKey = workoutDraftKey(localStorage.getItem("token") || "", splitId, dayId);
    return <WorkoutDay key={`${draftKey}:${splitId}:${dayId}`} splitId={splitId} dayId={dayId} draftKey={draftKey} />;
}

// The live workout screen: log weight/reps per set, see last time's numbers,
// manage exercises, and save the session.
function WorkoutDay({ splitId, dayId, draftKey }) {
    const { draft, updateDraft, storageError } = useWorkoutDraft(draftKey);
    const { setData, setCounts, newExerciseName, targetSets, submissionId } = draft;
    // Setters for the draft fields. Each call also saves the draft to localStorage.
    const setSetData = value => updateDraft("setData", value);
    const setSetCounts = value => updateDraft("setCounts", value);
    const setNewExerciseName = value => updateDraft("newExerciseName", value);
    const setTargetSets = value => updateDraft("targetSets", value);
    const [exercises, setExercises] = useState([]);
    const [settingsOpen, setSettingsOpen] = useState(false);
    const [day, setDay] = useState(null);
    const [previousSets, setPreviousSets] = useState([]);
    const [isFinishing, setIsFinishing] = useState(false);
    const [isAddingExercise, setIsAddingExercise] = useState(false);
    // Refs guard against double submits; the matching state values drive the button labels.
    const finishingRef = useRef(false);
    const addingExerciseRef = useRef(false);
    const scrollContainerRef = useRef(null);
    // On load: fetch the day and its exercises, then the previous workout's sets
    // (shown as "Previous: weight x reps" next to each input).
    useEffect(() => {
        const getPageData = async () => {
            const token = localStorage.getItem("token");
            const exerciseResponse = await fetch(
                `${API_URL}/splits/${splitId}/days/${dayId}/exercises`,
                {
                    headers: {
                        Authorization: `Bearer ${token}`
                    }
                }
            );
            if (!exerciseResponse.ok) {
                console.error("Could not load exercises");
                return;
            }
            const exerciseData = await exerciseResponse.json();
            setExercises(exerciseData.exercises);
            setDay(exerciseData.day);
            setTimeout(() => {
                scrollContainerRef.current?.scrollTo({
                    top: 0,
                    behavior: "auto"
                });
            }, 0);
            const previousResponse = await fetch(
                `${API_URL}/splits/${splitId}/days/${dayId}/previous-workout`,
                {
                    headers: {
                        Authorization: `Bearer ${token}`
                    }
                }
            );
            if (!previousResponse.ok) {
                console.error("Could not load previous workout");
                return;
            }
            const previousData = await previousResponse.json();
            setPreviousSets(previousData.sets);
        };
        getPageData();
    }, [splitId, dayId]);
    // Add a new exercise to the day and reset the form.
    const handleAddExercise = async (e) => {
        e.preventDefault();
        if (addingExerciseRef.current) return;

        if (!newExerciseName.trim()) {
            alert("Enter an exercise name");
            return;
        }
        addingExerciseRef.current = true;
        setIsAddingExercise(true);
        try {
            const token = localStorage.getItem("token");
            const response = await fetch(
                `${API_URL}/splits/${splitId}/days/${dayId}/exercises`,
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        Authorization: `Bearer ${token}`
                    },
                    body: JSON.stringify({
                        name: newExerciseName,
                        target_sets: Number(targetSets)
                    })
                }
            );
            if (!response.ok) {
                alert("Could not add exercise");
                return;
            }
            const newExercise = await response.json();
            setExercises([...exercises, newExercise]);
            setNewExerciseName("");
            setTargetSets(2);
        } catch (error) {
            console.error(error);
            alert("Could not add exercise. Please try again.");
        } finally {
            addingExerciseRef.current = false;
            setIsAddingExercise(false);
        }
    };
    // Store one typed weight or reps value at setData[exerciseId][setNumber][field].
    const handleSetChange = (
        exerciseId,
        setNumber,
        field,
        value
    ) => {
        setSetData((previous) => ({
            ...previous,
            [exerciseId]: {
                ...previous[exerciseId],
                [setNumber]: {
                    ...previous[exerciseId]?.[setNumber],
                    [field]: value
                }
            }
        }));
    };
    // Soft-delete an exercise on the server and drop it from the list.
    const handleDeleteExercise = async (exerciseId) => {
        const token = localStorage.getItem("token");
        const response = await fetch(
            `${API_URL}/splits/${splitId}/days/${dayId}/exercises/${exerciseId}`,
            {
                method: "DELETE",
                headers: {
                    Authorization: `Bearer ${token}`
                }
            }
        );
        if (!response.ok) {
            const errorData = await response.json();
            alert(errorData.detail || "Could not delete exercise");
            return;
        }
        setExercises(
            exercises.filter((exercise) => exercise.id !== exerciseId)
        );
    };
    // Save the whole session in one request. The submission ID is stored in the
    // draft before sending and kept until the server confirms, so pressing Finish
    // again after a dropped connection or a refresh can't save the workout twice.
    const handleFinishWorkout = async () => {
        if (finishingRef.current) return;
        const completedSets = collectCompletedSets(exercises, setData, setCounts);
        if (completedSets.length === 0) {
            alert("Enter a weight and at least one rep for a set before finishing your workout.");
            return;
        }
        if (!window.confirm("Are you sure you would like to save this workout?")) {
            return;
        }
        finishingRef.current = true;
        setIsFinishing(true);
        try {
            const token = localStorage.getItem("token");
            const send = (requestId) => {
                updateDraft("submissionId", requestId);
                return fetch(`${API_URL}/workouts/complete`, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        Authorization: `Bearer ${token}`
                    },
                    body: JSON.stringify({
                        request_id: requestId,
                        split_day_id: Number(dayId),
                        sets: completedSets
                    })
                });
            };
            let response = await send(submissionId || createSubmissionId());
            // 409: this ID was already saved with different entries (they were
            // edited after a save whose response never arrived). Let the user choose.
            if (response.status === 409) {
                if (!window.confirm("An earlier version of this workout was already saved (see Statistics). Save your current entries as an additional workout?")) {
                    return;
                }
                response = await send(createSubmissionId());
            }
            if (!response.ok) {
                const errorData = await response.json();
                // Validation errors send a list in `detail`, so only show plain strings.
                alert(typeof errorData.detail === "string" ? errorData.detail : "Could not save workout.");
                return;
            }
            const { sets: savedSets } = await response.json();
            // Newly saved sets replace older values for the same exercise and set number.
            setPreviousSets(previous => {
                const updated = new Map(previous.map(set => [`${set.exercise_id}:${set.set_number}`, set]));
                savedSets.forEach(set => updated.set(`${set.exercise_id}:${set.set_number}`, set));
                return [...updated.values()];
            });
            setSetData({});
            setSetCounts({});
            updateDraft("submissionId", "");
            alert("Workout saved!");
        } catch (error) {
            console.error(error);
            alert("Could not confirm the workout was saved. Your entries are still here; press Finish Workout to try again.");
        } finally {
            finishingRef.current = false;
            setIsFinishing(false);
        }
    };
    return (
        <div>
            <Navbar />
            {settingsOpen && <ExerciseSettings exercises={exercises} splitId={splitId} dayId={dayId}
                onClose={() => setSettingsOpen(false)} onSaved={updated => {
                    setExercises(updated);
                    setSetCounts(Object.fromEntries(updated.map(exercise => [exercise.id, exercise.target_sets])));
                    setSettingsOpen(false);
                }} />}
            <main className="page-content workout-page"><div className="header">
                <div><p className="eyebrow">WORKOUT SESSION</p><h1 className="day-header">{day?.name || "Your workout"}</h1><p className="muted">Log your sets. Build on your last session.</p></div>
                <div className="workout-header-actions">
                <button type="button" className="secondary-button" disabled={isFinishing || isAddingExercise || exercises.length === 0} onClick={() => setSettingsOpen(true)}>⚙ Exercise settings</button>
                <button
                    onClick={handleFinishWorkout}
                    disabled={isFinishing}
                    aria-busy={isFinishing}
                    className="finish-workout-btn-header"
                >
                    {isFinishing ? "Saving..." : "Finish Workout"}
                </button>
            </div></div>
            {storageError && <p role="alert" className="card-rename-error">{storageError}</p>}
            <div className="exercise-scroll-container" ref={scrollContainerRef}>
                {exercises.map((exercise) => (
                    <div className="exercise-card"key={exercise.id}>
                        <div>
                            <h3>
                                {exercise.exercise_order}. {exercise.name}
                            </h3>
                        </div>
                        {/* One input row per set. The count is the user's adjusted value, or the planned target_sets. */}
                        {Array.from({ length: setCounts[exercise.id] ?? exercise.target_sets }).map((_, index) => {
                            const setNumber = index + 1;
                            const previousSet = previousSets.find(
                                (set) =>
                                    set.exercise_id === exercise.id &&
                                    set.set_number === setNumber
                            );
                            return (
                                <div className="workout-set-row" key={index}>
                                    <span className = "set-txt">
                                        Set {setNumber}
                                    </span>
                                    <input
                                        type="number"
                                        placeholder="Weight"
                                        value={
                                            setData[exercise.id]?.[setNumber]?.weight ?? ""
                                        }
                                        className="weight-input"
                                        aria-label={`${exercise.name} set ${setNumber} weight`} min="0" step="any"
                                        onChange={(e) =>
                                            handleSetChange(
                                                exercise.id,
                                                setNumber,
                                                "weight",
                                                e.target.value
                                            )
                                        }
                                    />
                                    <input
                                        type="number"
                                        placeholder="Reps"
                                        value={
                                            setData[exercise.id]?.[setNumber]?.reps ?? ""
                                        }
                                        className="reps-input"
                                        aria-label={`${exercise.name} set ${setNumber} reps`} min="0"
                                        onChange={(e) =>
                                            handleSetChange(
                                                exercise.id,
                                                setNumber,
                                                "reps",
                                                e.target.value
                                            )
                                        }
                                    />
                                    <span className="prev-set-txt">
                                        {previousSet
                                            ? `Previous: ${previousSet.weight} x ${previousSet.reps}`
                                            : "Previous: —"}
                                    </span>
                                </div>
                            );
                        })}
                        <ExerciseNotes splitId={splitId} dayId={dayId} exercise={exercise} />
                        <div className="exercise-controls">
                            <button
                                type="button"
                                className="add-set-btn"
                                onClick={() => {
                                    setSetCounts((previous) => ({
                                        ...previous,
                                        [exercise.id]:
                                            (previous[exercise.id] ?? exercise.target_sets) + 1
                                    }));
                                }}
                            >
                                ＋ Add set
                            </button>
                            <button
                                type="button"
                                className="remove-set-btn"
                                onClick={() => {
                                    setSetCounts((previous) => ({
                                        ...previous,
                                        [exercise.id]: Math.max(
                                            1,
                                            (previous[exercise.id] ?? exercise.target_sets) - 1
                                        )
                                    }));
                                }}
                            >
                                Remove Set
                            </button>
                        </div>
                        <button
                            className="delete-btn"
                            onClick={() => handleDeleteExercise(exercise.id)}
                        >
                            Delete Exercise
                        </button>
                    </div>
                ))}
                <div className="workout-control-card">
                    <button
                        onClick={handleFinishWorkout}
                    disabled={isFinishing}
                    aria-busy={isFinishing}
                        className="finish-workout-btn"
                    >
                        {isFinishing ? "Saving..." : "Finish Workout"}
                    </button>
                    <h2>
                        Add Exercise
                    </h2>
                    <form onSubmit={handleAddExercise}>
                        <div className="add-exercise-inputs">
                            <input
                            type="text"
                            value={newExerciseName}
                            onChange={(e) =>
                                setNewExerciseName(e.target.value)
                            }
                            placeholder="Exercise name" required aria-label="Exercise name"
                            className="add-exercise-name"
                        />
                        <input
                            type="number"
                            min="1"
                            value={targetSets}
                            onChange={(e) =>
                                setTargetSets(Number(e.target.value))
                            }
                            placeholder="Sets" required aria-label="Target sets"
                            className="add-exercise-sets"
                        />
                        </div>
                        <button type="submit" className="add-exercise-btn" disabled={isAddingExercise} aria-busy={isAddingExercise}>
                            {isAddingExercise ? "Adding..." : "Add"}
                        </button>
                    </form>
                </div>
            </div></main>
        </div>
    );
}
export default DayPage;
