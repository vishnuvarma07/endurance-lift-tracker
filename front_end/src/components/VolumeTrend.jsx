import { useEffect, useRef, useState } from "react";

import { selectExerciseHistory, estimateOneRepMax, selectExerciseMaxPoints } from "../volumeTrends";

// Progress chart plus set history for one exercise, drawn as a hand-built SVG line chart.

const formatDate = date => new Date(date).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });

// `data` is the /stats/volume-trends response: { days, exercises, sessions }.
export default function VolumeTrend({ data }) {
    const chartRef = useRef(null);
    const [chartWidth, setChartWidth] = useState(740);
    const [period, setPeriod] = useState("all");
    const [visibleWorkouts, setVisibleWorkouts] = useState(20);
    const [selectedDay, setSelectedDay] = useState("");
    const [selectedExercise, setSelectedExercise] = useState("");
    // Fall back to the first day/exercise when nothing is selected or the selection no longer exists.
    const dayId = data.days.some(day => String(day.id) === selectedDay) ? selectedDay : String(data.days[0]?.id ?? "");
    const exercises = data.exercises.filter(exercise => String(exercise.day_id) === dayId);
    const exerciseId = exercises.some(exercise => String(exercise.id) === selectedExercise) ? selectedExercise : String(exercises[0]?.id ?? "");
    // History is newest first; reverse it so the chart runs left to right in time.
    const history = selectExerciseHistory(data.sessions, dayId, exerciseId, period);
    const points = selectExerciseMaxPoints([...history].reverse(), dayId, exerciseId);
    const metric = "Estimated 1RM";
    const formatValue = value => value.toLocaleString(undefined, { maximumFractionDigits: 1 });
    const pointDescription = point => `${formatDate(point.date)} · Set ${point.setNumber} (${point.weight} lb × ${point.reps})`;
    const [selectedPoint, setSelectedPoint] = useState(null);
    const active = points.find(point => String(point.id) === selectedPoint) ?? points.at(-1);
    // The y-axis leaves 10% headroom above the best value, and the x-axis is
    // scaled by real time between sessions rather than evenly spaced.
    const max = Math.max(1, ...points.map(point => point.volume)) * 1.1;
    const times = points.map(point => new Date(point.date).getTime());
    const start = times[0] ?? 0;
    const range = (times.at(-1) ?? 0) - start;
    const hasPoints = points.length > 0;
    // Watch the chart container's width so the SVG can re-layout for phones.
    // Re-run when the chart appears or disappears (hasPoints).
    useEffect(() => {
        const element = chartRef.current;
        if (!element) return;
        const observer = new ResizeObserver(entries => {
            setChartWidth(Math.max(1, entries[0].contentRect.width));
        });
        observer.observe(element);
        return () => observer.disconnect();
    }, [hasPoints]);
    // Layout constants: narrower margins and compact labels on small screens.
    // x()/y() map a point index or value to SVG pixel coordinates.
    const compact = chartWidth < 500;
    const left = compact ? 52 : 80;
    const right = chartWidth - (compact ? 12 : 40);
    const height = compact ? 280 : 320;
    const bottom = height - 50;
    const x = index => range ? left + (times[index] - start) / range * (right - left) : (left + right) / 2;
    const y = value => bottom - value / max * (bottom - 40);
    const axisValue = value => Math.round(value).toLocaleString(undefined, compact ? { notation: "compact", maximumFractionDigits: 1 } : {});
    const axisDate = date => new Date(date).toLocaleDateString(undefined, { month: "short", day: "numeric", ...(compact ? {} : { year: "numeric" }) });
    const label = exercises.find(exercise => String(exercise.id) === exerciseId)?.name;

    return <section className="volume-trend-panel" aria-labelledby="volume-heading">
        <div className="section-heading"><h2 id="volume-heading">Estimated one-rep max progress</h2><span className="muted">Highest estimated 1RM per session</span></div>
        {data.days.length === 0 ? <div className="empty-state"><h3>Your progress starts with a session.</h3><p>Log workout sets to see your progress.</p></div> : <>
            <div className="trend-filters">
                <label>Training day<select value={dayId} onChange={event => { setSelectedDay(event.target.value); setSelectedExercise(""); setSelectedPoint(null); setVisibleWorkouts(20); }}>{data.days.map(day => <option value={day.id} key={day.id}>{day.split_name} · {day.name}</option>)}</select></label>
                <label>Exercise<select value={exerciseId} disabled={exercises.length === 0} onChange={event => { setSelectedExercise(event.target.value); setSelectedPoint(null); setVisibleWorkouts(20); }}>{exercises.length === 0 && <option value="">No active exercises with recorded sets</option>}{exercises.map(exercise => <option value={exercise.id} key={exercise.id}>{exercise.name}</option>)}</select></label>
                <label>Time range<select value={period} onChange={event => { setPeriod(event.target.value); setVisibleWorkouts(20); setSelectedPoint(null); }}><option value="month">Past month</option><option value="year">Past year</option><option value="all">All time</option></select></label>
            </div>
            {points.length === 0 ? <p className="empty-state">No recorded sets for this selection.</p> : <>
                <div className="trend-readout" aria-live="polite"><h3>{label}</h3><p><strong>{formatValue(active.volume)} lb</strong><span className="muted"> · {pointDescription(active)}</span></p></div>
                <div className="volume-chart" ref={chartRef}><svg viewBox={`0 0 ${chartWidth} ${height}`} role="img" aria-label={`${label} ${metric} across ${points.length} sessions, in pounds`}>
                    {[0, 1, 2, 3, 4].map(tick => { const value = max * tick / 4; return <g key={tick}><line x1={left} x2={right} y1={y(value)} y2={y(value)} className="chart-grid"/><text x={left - 10} y={y(value) + 4} textAnchor="end">{axisValue(value)}</text></g>; })}
                    <text x={left} y="22">{metric} (lb)</text>
                    <polyline points={points.map((point, index) => `${x(index)},${y(point.volume)}`).join(" ")} className="chart-line"/>
                    {points.map((point, index) => <circle key={point.id} cx={x(index)} cy={y(point.volume)} r={point.id === active.id ? 7 : 5} className="chart-point"><title>{pointDescription(point)}: {formatValue(point.volume)} lb</title></circle>)}
                    <text x={left} y={height - 18}>{axisDate(points[0].date)}</text><text x={right} y={height - 18} textAnchor="end">{points.length > 1 ? axisDate(points.at(-1).date) : ""}</text>
                </svg></div>
                <label className="trend-session-picker">Inspect a session<select value={active.id} onChange={event => setSelectedPoint(event.target.value)}>{points.map((point, index) => <option key={point.id} value={point.id}>Session {index + 1} · {pointDescription(point)} · {formatValue(point.volume)} lb</option>)}</select></label>
                <p className="muted trend-note">{points.length === 1 ? "Log another session to see a trend. " : ""}{"Each point shows the highest set estimate from that session using weight × 36 / (37 − reps). Single-rep sets use the lifted weight. Skipped sets and sets with 37 or more reps are omitted."}</p>

            </>}
            <details className="exercise-set-history">
                <summary>All sets for {label || "this exercise"} · {history.length} workouts</summary>
                {history.length === 0 ? <p className="muted">No sets recorded in this time range.</p> : <>
                    <p className="muted">Showing {Math.min(visibleWorkouts, history.length)} of {history.length} workouts · newest first</p>
                    <div className="set-history-workouts">{history.slice(0, visibleWorkouts).map(workout => <section className="set-history-workout" key={workout.id}>
                        <h3><time dateTime={workout.date}>{new Date(workout.date).toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" })}</time></h3>
                        <div className="set-history-row set-history-labels" aria-hidden="true"><span>Set</span><span>Weight × reps</span><span>Est. 1RM</span></div>
                        <ul>{workout.sets.map(set => {
                            const estimate = estimateOneRepMax(Number(set.weight), Number(set.reps));
                            return <li className="set-history-row" key={set.id ?? set.set_number}><span>Set {set.set_number}</span><strong>{set.weight} lb × {set.reps}</strong><span aria-label="Estimated one rep max">{estimate === null ? "—" : `${formatValue(estimate)} lb`}</span></li>;
                        })}</ul>
                    </section>)}</div>
                    {visibleWorkouts < history.length && <button type="button" className="secondary-button" onClick={() => setVisibleWorkouts(value => value + 20)}>Show more workouts</button>}
                </>}
            </details>
        </>}
    </section>;
}
