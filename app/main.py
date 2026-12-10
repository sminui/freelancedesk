from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import llm, models, schemas
from .database import Base, engine, get_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="FreelanceDesk", lifespan=lifespan)


def order_out(o: models.Order) -> schemas.OrderOut:
    hours = sum(s.hours for s in o.stages)
    return schemas.OrderOut(
        id=o.id, title=o.title, brief=o.brief, client_id=o.client_id,
        deadline=o.deadline, rate=o.rate, status=o.status,
        stages=[schemas.StageOut.model_validate(s) for s in o.stages],
        total_hours=hours, price=round(hours * o.rate),
    )


def get_order(db: Session, oid: int) -> models.Order:
    o = db.get(models.Order, oid)
    if not o:
        raise HTTPException(404, "Заказ не найден")
    return o


@app.get("/api/health")
def health():
    return {"status": "ok", "database": engine.dialect.name}


@app.post("/api/clients", status_code=201)
def create_client(data: schemas.ClientIn, db: Session = Depends(get_db)):
    c = models.Client(**data.model_dump())
    db.add(c)
    db.commit()
    return {"id": c.id, "name": c.name, "contact": c.contact}


@app.get("/api/clients")
def list_clients(db: Session = Depends(get_db)):
    return [{"id": c.id, "name": c.name, "contact": c.contact}
            for c in db.scalars(select(models.Client))]


@app.post("/api/orders", status_code=201, response_model=schemas.OrderOut)
def create_order(data: schemas.OrderIn, db: Session = Depends(get_db)):
    if data.client_id and not db.get(models.Client, data.client_id):
        raise HTTPException(404, "Клиент не найден")
    o = models.Order(**data.model_dump())
    db.add(o)
    db.commit()
    return order_out(o)


@app.get("/api/orders", response_model=list[schemas.OrderOut])
def list_orders(db: Session = Depends(get_db)):
    orders = db.scalars(select(models.Order).order_by(models.Order.id.desc()))
    return [order_out(o) for o in orders]


@app.get("/api/orders/{oid}", response_model=schemas.OrderOut)
def read_order(oid: int, db: Session = Depends(get_db)):
    return order_out(get_order(db, oid))


@app.patch("/api/orders/{oid}", response_model=schemas.OrderOut)
def update_order(oid: int, data: schemas.OrderPatch, db: Session = Depends(get_db)):
    o = get_order(db, oid)
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(o, k, v)
    db.commit()
    return order_out(o)


@app.delete("/api/orders/{oid}", status_code=204)
def delete_order(oid: int, db: Session = Depends(get_db)):
    db.delete(get_order(db, oid))
    db.commit()


@app.post("/api/orders/{oid}/stages", status_code=201, response_model=schemas.StageOut)
def add_stage(oid: int, data: schemas.StageIn, db: Session = Depends(get_db)):
    o = get_order(db, oid)
    s = models.Stage(order_id=o.id, position=len(o.stages), **data.model_dump())
    db.add(s)
    db.commit()
    return s


@app.patch("/api/stages/{sid}", response_model=schemas.StageOut)
def update_stage(sid: int, data: schemas.StagePatch, db: Session = Depends(get_db)):
    s = db.get(models.Stage, sid)
    if not s:
        raise HTTPException(404, "Этап не найден")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.commit()
    return s


@app.delete("/api/stages/{sid}", status_code=204)
def delete_stage(sid: int, db: Session = Depends(get_db)):
    s = db.get(models.Stage, sid)
    if not s:
        raise HTTPException(404, "Этап не найден")
    db.delete(s)
    db.commit()


@app.post("/api/orders/{oid}/analyze")
def analyze(oid: int, db: Session = Depends(get_db)):
    o = get_order(db, oid)
    if not o.brief.strip():
        raise HTTPException(422, "У заказа пустое ТЗ")
    try:
        res = llm.analyze_brief(o.brief, o.rate)
    except llm.LLMError as e:
        if e.raw:
            db.add(models.AIGeneration(order_id=o.id, prompt="(см. ТЗ заказа)", response=e.raw))
            db.commit()
        raise HTTPException(502, str(e))
    g = models.AIGeneration(
        order_id=o.id, prompt=res["prompt"], response=res["raw"], model=res["model"],
        input_tokens=res["input_tokens"], output_tokens=res["output_tokens"],
        duration_ms=res["duration_ms"],
    )
    db.add(g)
    db.commit()
    return {"generation_id": g.id, "model": g.model, "analysis": res["analysis"]}


@app.post("/api/orders/{oid}/apply/{gid}", response_model=schemas.OrderOut)
def apply_generation(oid: int, gid: int, db: Session = Depends(get_db)):
    o = get_order(db, oid)
    g = db.get(models.AIGeneration, gid)
    if not g or g.order_id != o.id:
        raise HTTPException(404, "Генерация не найдена")
    try:
        analysis = schemas.AIAnalysis.model_validate(llm._extract_json(g.response))
    except Exception:
        raise HTTPException(422, "Сохранённый ответ невалиден")
    for s in list(o.stages):
        db.delete(s)
    db.flush()
    o.stages = [
        models.Stage(position=i, title=s.title, hours=s.hours)
        for i, s in enumerate(analysis.stages)
    ]
    db.commit()
    return order_out(o)


@app.get("/api/ai/history")
def ai_history(db: Session = Depends(get_db)):
    rows = db.scalars(select(models.AIGeneration).order_by(models.AIGeneration.id.desc()))
    return [{"id": g.id, "order_id": g.order_id, "model": g.model,
             "input_tokens": g.input_tokens, "output_tokens": g.output_tokens,
             "duration_ms": g.duration_ms, "created_at": g.created_at} for g in rows]


@app.get("/api/summary")
def summary(db: Session = Depends(get_db)):
    paid = pending = 0
    for o in db.scalars(select(models.Order)):
        price = order_out(o).price
        if o.status == "paid":
            paid += price
        else:
            pending += price
    return {"paid": paid, "pending": pending}


from pathlib import Path
from fastapi.responses import FileResponse


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")
