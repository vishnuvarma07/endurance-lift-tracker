"""FastAPI application: authentication plus the workout-tracking REST API.

Query design notes:
- Ownership checks are folded into the query that loads the data (a join
  against Split.user_id) instead of running a separate "does this split
  belong to you?" query first.
- Endpoints that need related rows fetch them with joins in one statement,
  so there are no per-row follow-up queries (the "N+1" problem).
- Renames and soft deletes run as a single UPDATE (with RETURNING where the
  row is sent back), not a SELECT followed by an UPDATE.
- Sessions keep loaded values after commit (see database.py), so writes don't
  need an extra db.refresh() SELECT before the response is sent.
"""

import os

from fastapi import FastAPI, Depends, HTTPException
from database import SessionLocal
from sqlalchemy import and_, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from pwdlib import PasswordHash
import models
import schemas
from datetime import datetime, timedelta, timezone

import jwt
from jwt.exceptions import InvalidTokenError

from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

load_dotenv()

# JWT signing settings. SECRET_KEY must be set in the environment (or .env).
SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# Reads "Authorization: Bearer <token>" from incoming requests.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

app = FastAPI()

# Front-end origins allowed to call this API from a browser.
origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://lift-tracker-rouge-ten.vercel.app",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


password_hasher = PasswordHash.recommended()

# The app doesn't create or change tables. Run `alembic upgrade head` before
# starting it (see alembic/README).


def get_db():
    """FastAPI dependency: open a session for one request and always close it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_token(data: dict, expires_delta: timedelta = None):
    """Sign a JWT containing `data`. Expires after 4 hours unless told otherwise."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(hours=4)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    """FastAPI dependency: decode the bearer token and load the matching user (401 if invalid)."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        user_id = int(user_id)
    except InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid Token")
    # db.get() is a primary-key lookup.
    user = db.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user


# ---------------------------------------------------------------------------
# Ownership helpers
# ---------------------------------------------------------------------------

def owned_split_ids(user_id: int, split_id: int):
    """Subquery that returns split_id only when that split belongs to user_id.

    Use it inside a WHERE clause, e.g. SplitDay.split_id.in_(owned_split_ids(...)),
    so the ownership check runs in the same statement as the real work.
    """
    return select(models.Split.id).where(
        models.Split.id == split_id,
        models.Split.user_id == user_id
    )


def owned_day_ids(user_id: int, split_id: int, day_id: int):
    """Subquery that returns day_id only when that day sits in a split owned by user_id."""
    return select(models.SplitDay.id).where(
        models.SplitDay.id == day_id,
        models.SplitDay.split_id.in_(owned_split_ids(user_id, split_id))
    )


def owned_exercise_filter(user_id: int, split_id: int, day_id: int, exercise_id: int, active_only: bool):
    """WHERE conditions matching one exercise in the given day, split, and user."""
    conditions = [
        models.Exercise.id == exercise_id,
        models.Exercise.split_day_id.in_(owned_day_ids(user_id, split_id, day_id)),
    ]
    if active_only:
        conditions.append(models.Exercise.is_active.is_(True))
    return conditions


def get_owned_exercise(splitId, dayId, exerciseId, db, current_user, active_only=True):
    """Load one exercise the user owns, or raise 404, in a single query."""
    exercise = db.query(models.Exercise).filter(
        *owned_exercise_filter(current_user.id, splitId, dayId, exerciseId, active_only)
    ).first()
    if not exercise:
        raise HTTPException(status_code=404, detail="Exercise not found")
    return exercise


def load_day_with_active_exercises(splitId, dayId, db, current_user):
    """Return (day, active exercises in order) for a day the user owns, or raise 404.

    One query: the day is joined to its split (the ownership check) and then
    LEFT JOINed to its active exercises. A day with no exercises still comes
    back as one row whose exercise column is None.
    """
    rows = (
        db.query(models.SplitDay, models.Exercise)
        .join(models.Split, models.Split.id == models.SplitDay.split_id)
        .outerjoin(
            models.Exercise,
            and_(
                models.Exercise.split_day_id == models.SplitDay.id,
                models.Exercise.is_active.is_(True)
            )
        )
        .filter(
            models.SplitDay.id == dayId,
            models.SplitDay.split_id == splitId,
            models.Split.user_id == current_user.id
        )
        .order_by(models.Exercise.exercise_order)
        .all()
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Split or day not found")
    day = rows[0][0]
    exercises = [exercise for _, exercise in rows if exercise is not None]
    return day, exercises


def require_name(name: str) -> str:
    """Trim a submitted name and reject it if it's blank (422)."""
    name = name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be blank")
    return name


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

@app.post("/register")
def register_user(
    user: schemas.UserCreate,
    db: Session = Depends(get_db)
):
    """Create an account. The username column's UNIQUE constraint catches duplicates."""
    hashed_password = password_hasher.hash(user.password)
    new_user = models.User(username=user.username, password_hash=hashed_password)
    db.add(new_user)
    try:
        # Insert straight away instead of checking for the username first. The
        # database rejects duplicates by itself, which saves a query and avoids
        # a race where two sign-ups with the same name both pass the check.
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Username already registered")
    return {"message": "User registered successfully", "user_id": new_user.id}


@app.post("/login")
def login_user(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    """Check a username and password, then return a bearer token."""
    existing_user = db.query(models.User).filter(models.User.username == form_data.username).first()

    # Same message for "no such user" and "wrong password", so the response
    # doesn't reveal which usernames exist.
    if existing_user is None:
        raise HTTPException(status_code=400, detail="Invalid username or password")

    if not password_hasher.verify(form_data.password, existing_user.password_hash):
        raise HTTPException(status_code=400, detail="Invalid username or password")

    access_token = create_token(data={"sub": str(existing_user.id)})

    return {
        "access_token": access_token,
        "token_type": "bearer"
    }


# ---------------------------------------------------------------------------
# Splits
# ---------------------------------------------------------------------------

@app.get("/splits")
def get_splits(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """List the user's splits, oldest first."""
    return (
        db.query(models.Split)
        .filter(models.Split.user_id == current_user.id)
        .order_by(models.Split.id)
        .all()
    )


@app.post("/splits")
def create_split(
    split: schemas.SplitCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Create a new split for the user."""
    new_split = models.Split(name=split.name, user_id=current_user.id)
    db.add(new_split)
    db.commit()
    return new_split


@app.get("/splits/{splitId}")
def get_split(
    splitId: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Fetch one split owned by the user."""
    split = db.query(models.Split).filter(
        models.Split.id == splitId,
        models.Split.user_id == current_user.id
    ).first()

    if not split:
        raise HTTPException(status_code=404, detail="Split not found")

    return split


@app.patch("/splits/{splitId}")
def rename_split(
    splitId: int,
    update_data: schemas.NameUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Rename a split using one UPDATE ... RETURNING statement."""
    name = require_name(update_data.name)
    split = db.execute(
        update(models.Split)
        .where(models.Split.id == splitId, models.Split.user_id == current_user.id)
        .values(name=name)
        .returning(models.Split)
    ).scalar_one_or_none()
    if not split:
        raise HTTPException(status_code=404, detail="Split not found")
    db.commit()
    return split


# ---------------------------------------------------------------------------
# Split days
# ---------------------------------------------------------------------------

@app.get("/splits/{splitId}/days")
def get_split_days(
    splitId: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """List a split's days in order.

    The split LEFT JOINs its days, so one query both checks ownership and
    loads the days. A split with no days still returns one row (day = None),
    which tells "empty split" apart from "not your split".
    """
    rows = (
        db.query(models.Split.id, models.SplitDay)
        .outerjoin(models.SplitDay, models.SplitDay.split_id == models.Split.id)
        .filter(models.Split.id == splitId, models.Split.user_id == current_user.id)
        .order_by(models.SplitDay.day_order)
        .all()
    )

    if not rows:
        raise HTTPException(status_code=404, detail="Split not found")

    return [day for _, day in rows if day is not None]


@app.post("/splits/{splitId}/days")
def create_split_day(
    splitId: int,
    split_day: schemas.SplitDayCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Add a day to the end of a split."""
    # One query checks ownership and counts the existing days (correlated
    # subquery), which gives the new day's position.
    day_count = (
        select(func.count(models.SplitDay.id))
        .where(models.SplitDay.split_id == models.Split.id)
        .scalar_subquery()
    )
    row = db.query(models.Split.id, day_count).filter(
        models.Split.id == splitId,
        models.Split.user_id == current_user.id
    ).first()

    if row is None:
        raise HTTPException(status_code=404, detail="Split not found")

    new_split_day = models.SplitDay(
        name=split_day.name,
        split_id=splitId,
        day_order=row[1] + 1
    )
    db.add(new_split_day)
    db.commit()
    return new_split_day


@app.get("/splits/{splitId}/days/{dayId}")
def get_split_day(
    splitId: int,
    dayId: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Fetch one day, checking that its split belongs to the user."""
    day = (
        db.query(models.SplitDay)
        .join(models.Split, models.Split.id == models.SplitDay.split_id)
        .filter(
            models.SplitDay.id == dayId,
            models.SplitDay.split_id == splitId,
            models.Split.user_id == current_user.id
        )
        .first()
    )

    if not day:
        raise HTTPException(status_code=404, detail="Day not found")

    return day


@app.patch("/splits/{splitId}/days/{dayId}")
def rename_split_day(
    splitId: int,
    dayId: int,
    update_data: schemas.NameUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Rename a day using one UPDATE ... RETURNING with the ownership check in WHERE."""
    name = require_name(update_data.name)
    day = db.execute(
        update(models.SplitDay)
        .where(
            models.SplitDay.id == dayId,
            models.SplitDay.split_id.in_(owned_split_ids(current_user.id, splitId))
        )
        .values(name=name)
        .returning(models.SplitDay)
    ).scalar_one_or_none()
    if not day:
        raise HTTPException(status_code=404, detail="Split or day not found")
    db.commit()
    return day


# ---------------------------------------------------------------------------
# Exercises
# ---------------------------------------------------------------------------

@app.post("/splits/{splitId}/days/{dayId}/exercises")
def create_exercise(
    splitId: int,
    dayId: int,
    exercise: schemas.ExerciseCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Add an exercise to the end of a day's list."""
    # One query checks ownership and finds the highest active exercise_order.
    # Deleted exercises are ignored so the numbering stays 1..n with no gaps.
    max_order = (
        select(func.coalesce(func.max(models.Exercise.exercise_order), 0))
        .where(
            models.Exercise.split_day_id == models.SplitDay.id,
            models.Exercise.is_active.is_(True)
        )
        .scalar_subquery()
    )
    row = (
        db.query(models.SplitDay.id, max_order)
        .join(models.Split, models.Split.id == models.SplitDay.split_id)
        .filter(
            models.SplitDay.id == dayId,
            models.SplitDay.split_id == splitId,
            models.Split.user_id == current_user.id
        )
        .first()
    )

    if row is None:
        raise HTTPException(status_code=404, detail="Split or day not found")

    new_exercise = models.Exercise(
        name=exercise.name,
        target_sets=exercise.target_sets,
        split_day_id=dayId,
        exercise_order=row[1] + 1
    )
    db.add(new_exercise)
    db.commit()
    return new_exercise


@app.get("/splits/{splitId}/days/{dayId}/exercises")
def get_exercises(
    splitId: int,
    dayId: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Return a day and its active exercises in order."""
    day, exercises = load_day_with_active_exercises(splitId, dayId, db, current_user)
    return {
        "exercises": exercises,
        "day": day
    }


@app.delete("/splits/{splitId}/days/{dayId}/exercises/{exerciseId}")
def delete_exercise(
    splitId: int,
    dayId: int,
    exerciseId: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Soft-delete an exercise (sets is_active to False) so its history stays intact.

    The active exercises after it move up one place, so the order has no gaps.
    """
    exercise = get_owned_exercise(splitId, dayId, exerciseId, db, current_user, active_only=False)
    if exercise.is_active:
        exercise.is_active = False
        db.execute(
            update(models.Exercise)
            .where(
                models.Exercise.split_day_id == exercise.split_day_id,
                models.Exercise.is_active.is_(True),
                models.Exercise.exercise_order > exercise.exercise_order
            )
            .values(exercise_order=models.Exercise.exercise_order - 1)
            .execution_options(synchronize_session=False)
        )
    db.commit()
    return {"message": "Exercise removed successfully"}


@app.put("/splits/{splitId}/days/{dayId}/exercise-settings")
def update_exercise_settings(
    splitId: int,
    dayId: int,
    settings: schemas.ExerciseSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Rename, resize, and reorder all of a day's active exercises at once.

    The request must list exactly the day's active exercises. If the list is
    out of date (another tab added or deleted one), the request gets a 409.
    """
    _, exercises = load_day_with_active_exercises(splitId, dayId, db, current_user)
    by_id = {exercise.id: exercise for exercise in exercises}
    ids = [item.id for item in settings.exercises]
    if len(ids) != len(set(ids)) or set(ids) != set(by_id):
        raise HTTPException(status_code=409, detail="Exercises changed. Close settings and reload the page before trying again.")
    for item in settings.exercises:
        if not item.name.strip() or item.target_sets < 1:
            raise HTTPException(status_code=422, detail="Each exercise needs a name and at least one set")
    # The list position becomes the new exercise_order (starting at 1).
    for order, item in enumerate(settings.exercises, start=1):
        exercise = by_id[item.id]
        exercise.name = item.name.strip()
        exercise.target_sets = item.target_sets
        exercise.exercise_order = order
    db.commit()
    return sorted(exercises, key=lambda exercise: exercise.exercise_order)


@app.put("/splits/{splitId}/days/{dayId}/exercises/{exerciseId}")
def update_exercise(
    splitId: int,
    dayId: int,
    exerciseId: int,
    exercise_data: schemas.ExerciseUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Replace an exercise with a new version in the same position.

    The old row is deactivated rather than edited, so sets recorded against it
    keep the old name and settings.
    """
    old_exercise = get_owned_exercise(splitId, dayId, exerciseId, db, current_user, active_only=True)
    old_exercise.is_active = False

    new_exercise = models.Exercise(
        name=exercise_data.name,
        target_sets=exercise_data.target_sets,
        split_day_id=dayId,
        exercise_order=old_exercise.exercise_order,
        is_active=True
    )
    db.add(new_exercise)
    db.commit()
    return new_exercise


# ---------------------------------------------------------------------------
# Exercise notes
# ---------------------------------------------------------------------------

@app.get("/splits/{splitId}/days/{dayId}/exercises/{exerciseId}/notes")
def get_exercise_note(
    splitId: int, dayId: int, exerciseId: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Return an exercise's notes ("" if none saved yet)."""
    # One query checks ownership and LEFT JOINs the note.
    row = (
        db.query(models.Exercise.id, models.ExerciseNote.content)
        .outerjoin(models.ExerciseNote, models.ExerciseNote.exercise_id == models.Exercise.id)
        .filter(*owned_exercise_filter(current_user.id, splitId, dayId, exerciseId, active_only=True))
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    return {"content": row.content or ""}


@app.put("/splits/{splitId}/days/{dayId}/exercises/{exerciseId}/notes")
def save_exercise_note(
    splitId: int, dayId: int, exerciseId: int,
    update_data: schemas.ExerciseNoteUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Create or overwrite an exercise's notes."""
    # One query checks ownership and loads any existing note.
    row = (
        db.query(models.Exercise.id, models.ExerciseNote)
        .outerjoin(models.ExerciseNote, models.ExerciseNote.exercise_id == models.Exercise.id)
        .filter(*owned_exercise_filter(current_user.id, splitId, dayId, exerciseId, active_only=True))
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    note = row[1]
    if note is None:
        note = models.ExerciseNote(exercise_id=exerciseId, content=update_data.content)
        db.add(note)
    else:
        note.content = update_data.content
    db.commit()
    return {"content": note.content}


# ---------------------------------------------------------------------------
# Workouts and sets
# ---------------------------------------------------------------------------

@app.post("/workouts")
def create_workout(
    workout: schemas.WorkoutCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Start a workout session for a day the user owns. It's timestamped in UTC."""
    day_id = (
        db.query(models.SplitDay.id)
        .join(models.Split, models.SplitDay.split_id == models.Split.id)
        .filter(
            models.SplitDay.id == workout.split_day_id,
            models.Split.user_id == current_user.id
        )
        .scalar()
    )

    if day_id is None:
        raise HTTPException(status_code=404, detail="Day not found")

    new_workout = models.Workouts(
        user_id=current_user.id,
        split_day_id=workout.split_day_id,
        date=datetime.now(timezone.utc)
    )
    db.add(new_workout)
    db.commit()
    return new_workout


@app.post("/sets")
def create_set(
    set_data: schemas.SetCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Record one set in a workout.

    Both the workout and the exercise must belong to the user. The two
    ownership checks run as two EXISTS subqueries inside one SELECT.
    """
    workout_owned = (
        select(models.Workouts.id)
        .where(
            models.Workouts.id == set_data.workout_id,
            models.Workouts.user_id == current_user.id
        )
        .exists()
    )
    exercise_owned = (
        select(models.Exercise.id)
        .join(models.SplitDay, models.SplitDay.id == models.Exercise.split_day_id)
        .join(models.Split, models.Split.id == models.SplitDay.split_id)
        .where(
            models.Exercise.id == set_data.exercise_id,
            models.Split.user_id == current_user.id
        )
        .exists()
    )
    has_workout, has_exercise = db.execute(select(workout_owned, exercise_owned)).one()

    if not has_workout:
        raise HTTPException(status_code=404, detail="Workout not found")
    if not has_exercise:
        raise HTTPException(status_code=404, detail="Exercise not found")

    new_set = models.Sets(
        exercise_id=set_data.exercise_id,
        workout_id=set_data.workout_id,
        set_number=set_data.set_number,
        weight=set_data.weight,
        reps=set_data.reps
    )
    db.add(new_set)
    db.commit()
    return new_set


def set_values(item):
    """The user-entered values of a set, in a form that can be sorted and compared."""
    return (item.exercise_id, item.set_number, item.weight, item.reps)


def replay_submission(request_id: str, data: schemas.CompletedWorkoutCreate, db: Session, user_id: int):
    """Handle a request_id that may already be saved.

    Returns None if it's new. If it was saved with the same contents, returns
    the stored workout, so a retry looks like the original success. If the
    contents differ, raises 409 instead of silently dropping the new entries.
    """
    # One query loads the earlier workout together with all of its sets.
    rows = (
        db.query(models.Workouts, models.Sets)
        .select_from(models.WorkoutSubmission)
        .join(models.Workouts, models.Workouts.id == models.WorkoutSubmission.workout_id)
        .join(models.Sets, models.Sets.workout_id == models.Workouts.id)
        .filter(
            models.WorkoutSubmission.user_id == user_id,
            models.WorkoutSubmission.request_id == request_id
        )
        .order_by(models.Sets.id)
        .all()
    )
    if not rows:
        return None
    workout = rows[0][0]
    saved_sets = [saved_set for _, saved_set in rows]
    same_day = workout.split_day_id == data.split_day_id
    if not same_day or sorted(map(set_values, saved_sets)) != sorted(map(set_values, data.sets)):
        raise HTTPException(status_code=409, detail="An earlier version of this workout was already saved.")
    return {"workout": workout, "sets": saved_sets}


@app.post("/workouts/complete")
def save_completed_workout(
    data: schemas.CompletedWorkoutCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Save a workout and all of its sets in one transaction (all or nothing).

    Safe to retry: sending the same request_id again returns the saved workout
    instead of creating another one.
    """
    # Read the id up front: a rollback would expire current_user.
    user_id = current_user.id
    request_id = str(data.request_id)

    # Checked first, so a retry still succeeds if the day was edited since.
    saved = replay_submission(request_id, data, db, user_id)
    if saved:
        return saved

    keys = [(item.exercise_id, item.set_number) for item in data.sets]
    if len(keys) != len(set(keys)):
        raise HTTPException(status_code=422, detail="Each set can only be listed once")

    # One query checks day ownership and lists the day's exercise IDs. Inactive
    # exercises are allowed, so a workout isn't lost if one was removed in
    # another tab while it was being logged.
    rows = (
        db.query(models.SplitDay.id, models.Exercise.id)
        .join(models.Split, models.Split.id == models.SplitDay.split_id)
        .outerjoin(models.Exercise, models.Exercise.split_day_id == models.SplitDay.id)
        .filter(
            models.SplitDay.id == data.split_day_id,
            models.Split.user_id == user_id
        )
        .all()
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Day not found")
    day_exercise_ids = {exercise_id for _, exercise_id in rows}
    if any(item.exercise_id not in day_exercise_ids for item in data.sets):
        raise HTTPException(status_code=404, detail="Exercise not found")

    try:
        workout = models.Workouts(
            user_id=user_id,
            split_day_id=data.split_day_id,
            date=datetime.now(timezone.utc)
        )
        db.add(workout)
        # flush() sends the INSERT to get the new ID, but commits nothing yet.
        db.flush()
        new_sets = [models.Sets(workout_id=workout.id, **item.model_dump()) for item in data.sets]
        db.add_all(new_sets)
        db.add(models.WorkoutSubmission(user_id=user_id, request_id=request_id, workout_id=workout.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        # Two copies of this request can arrive together. The primary key lets
        # only one commit; the other returns what the winner saved.
        saved = replay_submission(request_id, data, db, user_id)
        if saved:
            return saved
        raise

    return {"workout": workout, "sets": new_sets}


@app.get("/splits/{splitId}/days/{dayId}/previous-workout")
def get_previous_workout(
    splitId: int,
    dayId: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Return the most recent workout for a day plus the latest value of every set.

    "Latest value" is per (exercise, set number), so a set the most recent
    session skipped still shows what was lifted the last time it was done.
    """
    # Query 1: ownership check and the newest workout. The day LEFT JOINs the
    # user's workouts for it, newest first. No row means the day isn't the
    # user's. A row whose workout is None means the user hasn't logged it yet.
    row = (
        db.query(models.SplitDay.id, models.Workouts)
        .join(models.Split, models.Split.id == models.SplitDay.split_id)
        .outerjoin(
            models.Workouts,
            and_(
                models.Workouts.split_day_id == models.SplitDay.id,
                models.Workouts.user_id == current_user.id
            )
        )
        .filter(
            models.SplitDay.id == dayId,
            models.SplitDay.split_id == splitId,
            models.Split.user_id == current_user.id
        )
        .order_by(models.Workouts.date.desc(), models.Workouts.id.desc())
        .first()
    )

    if row is None:
        raise HTTPException(status_code=404, detail="Split or day not found")

    previous_workout = row[1]
    if previous_workout is None:
        return {"previous_workout": None, "sets": []}

    # Query 2: the newest set per (exercise, set number). ROW_NUMBER() numbers
    # each group's sets from newest (1) to oldest, and only rank 1 is kept. The
    # database does the de-duplication, so only one row per set comes back
    # instead of every set from every past session.
    ranked = (
        select(
            models.Sets.id.label("set_id"),
            func.row_number().over(
                partition_by=(models.Sets.exercise_id, models.Sets.set_number),
                order_by=(models.Workouts.date.desc(), models.Workouts.id.desc(), models.Sets.id.desc())
            ).label("recency")
        )
        .join(models.Workouts, models.Sets.workout_id == models.Workouts.id)
        .where(
            models.Workouts.user_id == current_user.id,
            models.Workouts.split_day_id == dayId
        )
        .subquery()
    )
    latest_sets = (
        db.query(models.Sets)
        .join(ranked, ranked.c.set_id == models.Sets.id)
        .filter(ranked.c.recency == 1)
        .order_by(models.Sets.exercise_id, models.Sets.set_number)
        .all()
    )

    return {
        "previous_workout": previous_workout,
        "sets": latest_sets
    }


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

@app.get("/stats")
def get_stats(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Lifetime totals: workouts, sets, and volume (weight x reps).

    All three numbers come from one aggregate query, so the individual set
    rows never leave the database.
    """
    total_workouts, total_sets, total_volume = (
        db.query(
            func.count(func.distinct(models.Workouts.id)),
            func.count(models.Sets.id),
            func.coalesce(func.sum(models.Sets.weight * models.Sets.reps), 0)
        )
        # LEFT JOIN so workouts with no sets still count toward total_workouts.
        .select_from(models.Workouts)
        .outerjoin(models.Sets, models.Sets.workout_id == models.Workouts.id)
        .filter(models.Workouts.user_id == current_user.id)
        .one()
    )

    return {
        "total_workouts": total_workouts,
        "total_sets": total_sets,
        "total_volume": total_volume
    }


@app.get("/recent/workouts")
def get_recent_workouts(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """The user's five most recent workouts, each with its exercises and sets.

    A subquery picks the five newest workouts. The outer query LEFT JOINs each
    one to its day, sets, and exercises, so everything arrives in one round
    trip. The old version ran 2 queries per workout plus 1 per set.
    """
    recent = (
        select(models.Workouts.id, models.Workouts.date, models.Workouts.split_day_id)
        .where(models.Workouts.user_id == current_user.id)
        .order_by(models.Workouts.date.desc(), models.Workouts.id.desc())
        .limit(5)
        .subquery()
    )
    rows = (
        db.query(
            recent.c.id.label("workout_id"),
            recent.c.date,
            models.SplitDay.name.label("day_name"),
            models.Sets.exercise_id,
            models.Exercise.name.label("exercise_name"),
            models.Sets.set_number,
            models.Sets.weight,
            models.Sets.reps
        )
        .select_from(recent)
        .outerjoin(models.SplitDay, models.SplitDay.id == recent.c.split_day_id)
        .outerjoin(models.Sets, models.Sets.workout_id == recent.c.id)
        .outerjoin(models.Exercise, models.Exercise.id == models.Sets.exercise_id)
        .order_by(
            recent.c.date.desc(), recent.c.id.desc(),
            models.Sets.exercise_id, models.Sets.set_number
        )
        .all()
    )

    # The rows are flat (one per set). Group them into workout -> exercises -> sets.
    # Python dicts keep insertion order, so the SQL ordering carries through.
    workouts = {}
    for row in rows:
        workout = workouts.get(row.workout_id)
        if workout is None:
            workout = workouts[row.workout_id] = {
                "id": row.workout_id,
                "date": row.date,
                "day_name": row.day_name or "Deleted training day",
                "exercises": {}
            }
        # A workout with no sets comes back as a single row with NULL set columns.
        if row.exercise_id is None:
            continue
        exercise = workout["exercises"].setdefault(row.exercise_id, {
            "exercise_id": row.exercise_id,
            "name": row.exercise_name or "Deleted exercise",
            "sets": []
        })
        exercise["sets"].append({
            "set_number": row.set_number,
            "weight": row.weight,
            "reps": row.reps
        })

    for workout in workouts.values():
        workout["exercises"] = list(workout["exercises"].values())
    return list(workouts.values())


@app.get("/stats/volume-trends")
def get_volume_trends(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Every recorded set for the user, grouped for the progress chart.

    Returns:
      days      - training days that have at least one logged set
      exercises - active exercises that have at least one logged set
      sessions  - one entry per workout with total volume, per-exercise
                  volume, and per-exercise set lists
    """
    # One joined query that selects only the columns it uses, instead of five
    # full ORM objects per set.
    rows = (
        db.query(
            models.Workouts.id.label("workout_id"),
            models.Workouts.date,
            models.Sets.id.label("set_id"),
            models.Sets.set_number,
            models.Sets.weight,
            models.Sets.reps,
            models.Exercise.id.label("exercise_id"),
            models.Exercise.name.label("exercise_name"),
            models.Exercise.is_active,
            models.SplitDay.id.label("day_id"),
            models.SplitDay.name.label("day_name"),
            models.Split.name.label("split_name")
        )
        .join(models.Sets, models.Sets.workout_id == models.Workouts.id)
        .join(models.Exercise, models.Exercise.id == models.Sets.exercise_id)
        .join(models.SplitDay, models.SplitDay.id == models.Workouts.split_day_id)
        .join(models.Split, models.Split.id == models.SplitDay.split_id)
        .filter(models.Workouts.user_id == current_user.id, models.Split.user_id == current_user.id)
        # Exercise/set tiebreakers keep the output stable. Without them Postgres
        # may return a workout's sets in any order, which would change which
        # exercise the chart picker selects by default.
        .order_by(
            models.Workouts.date.asc(), models.Workouts.id.asc(),
            models.Sets.exercise_id, models.Sets.set_number
        )
        .all()
    )
    days = {}
    exercises = {}
    sessions = {}
    for row in rows:
        days[row.day_id] = {"id": row.day_id, "name": row.day_name, "split_name": row.split_name}
        # Deactivated exercises stay out of the picker, but their sets still
        # count toward the session's total volume below.
        if row.is_active:
            exercises[row.exercise_id] = {"id": row.exercise_id, "name": row.exercise_name, "day_id": row.day_id}
        if row.workout_id not in sessions:
            # SQLite returns naive datetimes. They're stored as UTC, so label them.
            date = row.date
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            sessions[row.workout_id] = {
                "id": row.workout_id, "date": date.isoformat(), "day_id": row.day_id,
                "volume": 0, "exercise_volumes": {}, "exercise_sets": {}
            }
        session = sessions[row.workout_id]
        volume = row.weight * row.reps
        session["volume"] += volume
        # String keys: JSON object keys are always strings anyway.
        key = str(row.exercise_id)
        session["exercise_volumes"][key] = session["exercise_volumes"].get(key, 0) + volume
        session["exercise_sets"].setdefault(key, []).append({
            "id": row.set_id, "set_number": row.set_number,
            "weight": row.weight, "reps": row.reps
        })
    return {"days": list(days.values()), "exercises": list(exercises.values()), "sessions": list(sessions.values())}
