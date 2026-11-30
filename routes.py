from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from db import get_db
from models import MatchRequest, User

router = APIRouter(prefix="/penzi", tags=["Penzi"])

WELCOME = (
    "Welcome to our dating service with 6000 potential dating partners! "
    "To register SMS start#name#age#gender#county#town to 22141. "
    "E.g., start#John Doe#26#Male#Nakuru#Naivasha"
)
VALID_MARITAL = ("single", "married", "divorced", "widowed")
PAGE_SIZE = 3


class SMSIn(BaseModel):
    phone_number: str
    message: str


def get_user(db: Session, phone: str) -> User:
    user = db.scalar(select(User).where(User.phone_number == phone))
    if user is None:
        raise HTTPException(
            status_code=404,
            detail="Number not registered. Register first with start#name#age#gender#county#town",
        )
    return user


def opposite(gender: str):
    """Negate the gender: male -> female, female -> male."""
    return ("female", "ladies") if gender == "male" else ("male", "men")


def page_rows(db: Session, user: User, lo: int, hi: int, town: str, page: int):
    target, _ = opposite(user.gender)
    filters = (
        User.gender == target,
        User.age.between(lo, hi),
        func.lower(User.town) == town.lower(),
        User.id != user.id,
    )
    total = db.scalar(select(func.count()).select_from(User).where(*filters))
    rows = db.scalars(
        select(User).where(*filters).order_by(User.id)
        .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)
    ).all()
    return total, rows


def build_reply(rows, total: int, page: int, label: str) -> str:
    text = "\n".join(f"{r.full_name} aged {r.age}, {r.phone_number}." for r in rows)
    remaining = total - (page - 1) * PAGE_SIZE - len(rows)
    if remaining > 0:
        text += f"\nSend NEXT to 22141 to receive details of the remaining {remaining} {label}."
    return text


# Step 0: activation (PENZI)
@router.post("/activate")
def activate(sms: SMSIn):
    if sms.message.strip().upper() != "PENZI":
        raise HTTPException(status_code=400, detail="Send PENZI to activate the service.")
    return {"to": sms.phone_number, "message": WELCOME}


# Step 1: initial registration -> INSERTS a new row
@router.post("/register", status_code=201)
def register(sms: SMSIn, db: Session = Depends(get_db)):
    text = sms.message.strip()
    if not text.lower().startswith("start#"):
        raise HTTPException(status_code=400, detail="Message must start with start#")

    parts = [p.strip() for p in text.split("#")]
    if len(parts) != 6 or not all(parts[1:]):
        raise HTTPException(status_code=400, detail="Invalid format. Use start#name#age#gender#county#town")

    _, name, age, gender, county, town = parts
    if not age.isdigit() or int(age) < 18:
        raise HTTPException(status_code=400, detail="Age must be a number, 18 or above.")
    if gender.lower() not in ("male", "female"):
        raise HTTPException(status_code=400, detail="Gender must be Male or Female.")
    if db.scalar(select(User).where(User.phone_number == sms.phone_number)):
        raise HTTPException(status_code=409, detail="This number is already registered.")

    user = User(full_name=name, age=int(age), phone_number=sms.phone_number,
                gender=gender.lower(), county=county, town=town)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This number is already registered.")
    db.refresh(user)

    return {
        "to": sms.phone_number,
        "user_id": user.id,
        "message": (
            f"Your profile has been created successfully {name.split()[0]}. "
            "SMS details#levelOfEducation#profession#maritalStatus#religion#ethnicity to 22141. "
            "E.g., details#diploma#driver#single#christian#mijikenda"
        ),
    }


# Step 2: details -> UPDATES the same row
@router.post("/details")
def details(sms: SMSIn, db: Session = Depends(get_db)):
    text = sms.message.strip()
    if not text.lower().startswith("details#"):
        raise HTTPException(status_code=400, detail="Message must start with details#")

    user = get_user(db, sms.phone_number)

    parts = [p.strip() for p in text.split("#")]
    if len(parts) != 6 or not all(parts[1:]):
        raise HTTPException(
            status_code=400,
            detail="Invalid format. Use details#levelOfEducation#profession#maritalStatus#religion#ethnicity",
        )

    _, education, profession, marital, religion, ethnicity = parts
    if marital.lower() not in VALID_MARITAL:
        raise HTTPException(status_code=400, detail=f"Marital status must be one of: {', '.join(VALID_MARITAL)}.")

    user.level_of_education = education
    user.profession = profession
    user.marital_status = marital.lower()
    user.religion = religion.lower()
    user.ethnicity = ethnicity
    db.commit()

    return {
        "to": sms.phone_number,
        "user_id": user.id,
        "message": (
            "This is the last stage of registration. SMS a brief description of yourself "
            "to 22141 starting with the word MYSELF. E.g., MYSELF chocolate, lovely, sexy etc."
        ),
    }


# Step 3: self-description -> UPDATES the same row
@router.post("/myself")
def myself(sms: SMSIn, db: Session = Depends(get_db)):
    text = sms.message.strip()
    if not text.upper().startswith("MYSELF"):
        raise HTTPException(status_code=400, detail="Message must start with MYSELF")

    user = get_user(db, sms.phone_number)

    description = text[6:].strip()
    if not description:
        raise HTTPException(status_code=400, detail="Add a description after MYSELF, e.g. MYSELF tall, dark and handsome")

    user.description = description
    db.commit()

    return {
        "to": sms.phone_number,
        "user_id": user.id,
        "message": (
            "You are now registered for dating. To search for a MPENZI, SMS match#age-age#town "
            "to 22141 and meet the person of your dreams. E.g., match#23-25#Kisumu"
        ),
    }


# Step 4: match#23-25#Nairobi
@router.post("/match")
def match(sms: SMSIn, db: Session = Depends(get_db)):
    parts = [p.strip() for p in sms.message.strip().split("#")]
    # section 1 ("match") is ignored apart from a basic check
    if len(parts) != 3 or parts[0].lower() != "match" or not parts[2]:
        raise HTTPException(status_code=400, detail="Invalid format. Use match#age-age#town, e.g. match#23-25#Nairobi")

    ages = parts[1].split("-")                     # section 2 -> min and max age
    if len(ages) != 2 or not all(a.strip().isdigit() for a in ages):
        raise HTTPException(status_code=400, detail="Ages must look like 23-25")
    lo, hi = sorted(int(a) for a in ages)
    town = parts[2]                                # section 3 -> town, as it is

    user = get_user(db, sms.phone_number)          # 1. searcher's gender
    _, label = opposite(user.gender)               #    negated gender

    total, rows = page_rows(db, user, lo, hi, town, page=1)   # 2. ages + negated gender, limit 3
    if total == 0:
        return {"to": sms.phone_number, "messages": [
            f"Sorry, we have no {label} matching your choice. Try a different age range or town."]}

    # 3 + 4: save the request (one row per phone number), page starts at 1
    req = db.scalar(select(MatchRequest).where(MatchRequest.phone_number == sms.phone_number))
    if req is None:
        req = MatchRequest(phone_number=sms.phone_number, min_age=lo, max_age=hi, town=town, page=1)
        db.add(req)
    else:
        req.min_age, req.max_age, req.town, req.page = lo, hi, town, 1
        req.request_date = func.now()
    db.commit()

    return {"to": sms.phone_number, "total": total, "page": 1, "messages": [
        f"We have {total} {label} who match your choice! We will send you details of "
        f"{len(rows)} of them shortly. To get more details about one, SMS their number "
        "e.g., 0722010203 to 22141",
        build_reply(rows, total, 1, label),
    ]}


# Step 5: NEXT
@router.post("/next")
def next_matches(sms: SMSIn, db: Session = Depends(get_db)):
    if sms.message.strip().upper() != "NEXT":
        raise HTTPException(status_code=400, detail="Send NEXT to see more matches.")

    user = get_user(db, sms.phone_number)          # gender again
    _, label = opposite(user.gender)

    req = db.scalar(select(MatchRequest).where(MatchRequest.phone_number == sms.phone_number))
    if req is None:
        return {"to": sms.phone_number, "messages": [
            "You have no active search. SMS match#age-age#town to 22141."]}

    total, _ = page_rows(db, user, req.min_age, req.max_age, req.town, page=1)
    if total == 0:
        return {"to": sms.phone_number, "messages": [
            f"Sorry, we have no {label} matching your choice. Try a different age range or town."]}

    page = req.page + 1
    if (page - 1) * PAGE_SIZE >= total:            # offset is past the results -> page 1
        page = 1

    total, rows = page_rows(db, user, req.min_age, req.max_age, req.town, page)
    req.page = page
    req.request_date = func.now()
    db.commit()

    return {"to": sms.phone_number, "page": page, "messages": [build_reply(rows, total, page, label)]}
