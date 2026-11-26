"""Pydantic request-body schemas.

FastAPI validates each incoming JSON body against one of these classes and
returns a 422 response automatically when a field is missing or has the wrong
type.
"""

from pydantic import BaseModel, ConfigDict


class UserCreate(BaseModel):
    """Body for POST /register."""
    username: str
    password: str


class UserLogin(BaseModel):
    """Login credentials. /login actually reads OAuth2 form data instead."""
    username: str
    password: str


class ExerciseCreate(BaseModel):
    """Body for adding an exercise to a training day."""
    name: str
    target_sets: int


class SplitCreate(BaseModel):
    """Body for creating a split."""
    name: str


class ExerciseUpdate(BaseModel):
    """Body for replacing one exercise's name and planned set count."""
    name: str
    target_sets: int


class SplitDayCreate(BaseModel):
    """Body for adding a training day to a split."""
    name: str


class WorkoutCreate(BaseModel):
    """Body for starting a workout session for a training day."""
    split_day_id: int


class SetCreate(BaseModel):
    """Body for recording one set inside a workout."""
    exercise_id: int
    workout_id: int
    set_number: int
    weight: float
    reps: int


class NameUpdate(BaseModel):
    """Body for renaming a split or a day. Surrounding whitespace is trimmed."""
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str


class ExerciseSettingsItem(BaseModel):
    """One exercise row in the exercise settings dialog."""
    id: int
    name: str
    target_sets: int


class ExerciseSettingsUpdate(BaseModel):
    """Every active exercise for a day. List position becomes the new order."""
    exercises: list[ExerciseSettingsItem]


class ExerciseNoteUpdate(BaseModel):
    """Body for saving an exercise's notes."""
    content: str
