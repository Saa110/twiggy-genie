"""Opening suggestions by time of day in India. Plain rules, no LLM."""

from datetime import datetime

_BY_TIME = [
    (5, 11, "Good morning", ["Idli for breakfast", "A light upma", "Something mild"]),
    (11, 16, "Lunch time", ["A filling thali", "Biryani for one under ₹300", "A healthy bowl"]),
    (16, 19, "Chai time", ["Something crunchy and spicy", "Pani puri", "A quick snack"]),
    (19, 23, "Dinner time", ["Dinner in 40 minutes", "Paneer with rice", "Noodles for two"]),
    (23, 29, "Late night", ["A dessert under ₹150", "Something mild and quick", "Fried rice"]),
]


def suggestions(at: datetime, diet: str) -> dict:
    hour = at.hour if at.hour >= 5 else at.hour + 24
    _, _, greeting, ideas = next(row for row in _BY_TIME if row[0] <= hour < row[1])
    prefix = {"jain": "Jain: ", "veg": "Veg: "}.get(diet, "")
    return {"greeting": greeting, "ideas": [prefix + i for i in ideas]}
