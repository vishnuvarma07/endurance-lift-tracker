"""SQLAlchemy ORM models: one class per database table.

Ownership flows downward: a User owns Splits, a Split has SplitDays, and a
SplitDay has Exercises. A Workout is one logged session of a SplitDay, and Sets
are the individual weight x reps entries recorded during that workout.
"""

from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Float, Boolean, Index
from database import Base


class User(Base):
    """An account. Passwords are stored only as a hash."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    # unique=True also gives the column an index, so login lookups are fast.
    username = Column(String, nullable=False, unique=True)
    password_hash = Column(String, nullable=False)


class Split(Base):
    """A named training program (for example "Push / Pull / Legs")."""
    __tablename__ = "split"
    # Every split query filters by owner.
    __table_args__ = (Index("ix_split_user_id", "user_id"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)


class SplitDay(Base):
    """One training day inside a split, shown in day_order."""
    __tablename__ = "split_day"
    # Covers "days for this split, in order" without a separate sort step.
    __table_args__ = (Index("ix_split_day_split_id_order", "split_id", "day_order"),)

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    split_id = Column(Integer, ForeignKey("split.id"), nullable=False)
    day_order = Column(Integer, nullable=False)


class Exercise(Base):
    """An exercise planned for a training day.

    Exercises are never hard-deleted, because recorded sets still point at
    them. Deleting or editing an exercise sets is_active to False, so the
    history keeps the exercise's original name.
    """
    __tablename__ = "split_day_exercises"
    # Covers "exercises for this day, in order".
    __table_args__ = (Index("ix_exercises_day_id_order", "split_day_id", "exercise_order"),)

    id = Column(Integer, primary_key=True)
    split_day_id = Column(Integer, ForeignKey("split_day.id"), nullable=False)
    name = Column(String, nullable=False)
    exercise_order = Column(Integer, nullable=False)
    target_sets = Column(Integer, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)


class Workouts(Base):
    """One completed workout session for a training day."""
    __tablename__ = "workouts"
    __table_args__ = (
        # Recent workouts: a user's sessions, newest first.
        Index("ix_workouts_user_id_date", "user_id", "date"),
        # Previous workout: a user's sessions for one day, newest first.
        Index("ix_workouts_user_day_date", "user_id", "split_day_id", "date"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    split_day_id = Column(Integer, ForeignKey("split_day.id"), nullable=False)
    date = Column(DateTime, nullable=False)


class Sets(Base):
    """A single recorded set (weight x reps) within a workout."""
    __tablename__ = "sets"
    # Every set query reaches sets through their workout.
    __table_args__ = (Index("ix_sets_workout_id", "workout_id"),)

    id = Column(Integer, primary_key=True)
    exercise_id = Column(
        Integer,
        ForeignKey("split_day_exercises.id"),
        nullable=False
    )
    workout_id = Column(Integer, ForeignKey("workouts.id"), nullable=False)
    set_number = Column(Integer, nullable=False)
    weight = Column(Float, nullable=False)
    reps = Column(Integer, nullable=False)


class WorkoutSubmission(Base):
    """Remembers which client request created each workout.

    The browser sends a unique request_id with every finished workout. The
    composite primary key lets the database refuse to save the same ID twice for
    one user, so a retried request can't create a duplicate workout.
    """
    __tablename__ = "workout_submissions"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    request_id = Column(String(36), primary_key=True)
    workout_id = Column(Integer, ForeignKey("workouts.id"), nullable=False)


class ExerciseNote(Base):
    """Free-text notes for an exercise. Each exercise has at most one note."""
    __tablename__ = "exercise_notes"

    exercise_id = Column(Integer, ForeignKey("split_day_exercises.id"), primary_key=True)
    content = Column(String, nullable=False, default="")
