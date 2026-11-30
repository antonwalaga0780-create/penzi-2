from fastapi import FastAPI, Depends
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from db import get_db
from models import User
from routes import router

app = FastAPI()
app.include_router(router)


@app.get("/")
def read_root():
    return {"message": "Hello, World!"}


@app.get("/db-test")
def db_test(db: Session = Depends(get_db)):
    version = db.scalar(text("SELECT VERSION()"))
    return {"status": "connected", "mysql_version": version}
