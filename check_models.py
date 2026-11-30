from sqlalchemy import select, func, inspect
from db import engine, SessionLocal
from models import User

real = {c["name"] for c in inspect(engine).get_columns("users")}
mine = {c.name for c in User.__table__.columns}
print("In table but not in model:", real - mine)
print("In model but not in table:", mine - real)

with SessionLocal() as db:
    print("Users:", db.scalar(select(func.count()).select_from(User)))