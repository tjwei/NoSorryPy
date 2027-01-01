"""FastAPI served by uvicorn, called with requests, httpx and a websocket; SQLite through SQLAlchemy behind it."""
import asyncio, json, os, socket, tempfile, threading, time
import httpx, requests, uvicorn, websockets
from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import ForeignKey, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Author(Base):
    __tablename__ = "author"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    books: Mapped[list["Book"]] = relationship(back_populates="author", order_by="Book.id")


class Book(Base):
    __tablename__ = "book"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    pages: Mapped[int]
    author_id: Mapped[int] = mapped_column(ForeignKey("author.id"))
    author: Mapped[Author] = relationship(back_populates="books")


folder = tempfile.TemporaryDirectory()
engine = create_engine(f"sqlite:///{folder.name}/books.db")
Base.metadata.create_all(engine)
app = FastAPI(title="library")


def session():
    with Session(engine) as s:
        yield s


class BookIn(BaseModel):
    title: str = Field(min_length=1)
    pages: int = Field(gt=0)
    author: str

    @field_validator("title")
    @classmethod
    def clean(cls, v):
        return v.strip().title()


class BookOut(BaseModel):
    id: int
    title: str
    pages: int


@app.post("/books", response_model=BookOut, status_code=201)
def add(book: BookIn, s: Session = Depends(session)):
    who = s.scalar(select(Author).where(Author.name == book.author)) or Author(name=book.author)
    b = Book(title=book.title, pages=book.pages, author=who)
    s.add(b)
    s.commit()
    return b


@app.get("/books/{n}", response_model=BookOut)
def get(n: int, s: Session = Depends(session)):
    b = s.get(Book, n)
    if b is None:
        raise HTTPException(404, "no such book")
    return b


@app.get("/stats")
async def stats(least: int = Query(0, ge=0), s: Session = Depends(session)):
    q = select(Author.name, func.count(), func.sum(Book.pages)).join(Book).where(Book.pages >= least).group_by(Author.name).order_by(Author.name)
    return [list(r) for r in s.execute(q)]


@app.websocket("/ws")
async def ws(w: WebSocket):
    await w.accept()
    async for m in w.iter_text():
        await w.send_json({"echo": m, "n": len(m)})
        if m == "bye":
            break
    await w.close()


sock = socket.socket()
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
t = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
t.start()
while not server.started:
    time.sleep(0.01)
url = f"http://127.0.0.1:{port}"
with requests.Session() as c:
    for i in range(30):
        r = c.post(url + "/books", json={"title": f" book {i} ", "pages": 10 * i + 5, "author": f"writer {i % 4}"})
        print(r.status_code, r.json())
    print(c.post(url + "/books", json={"title": "", "pages": -1}).text)
    print(c.get(url + "/books/7").json(), c.get(url + "/books/99").status_code, c.get(url + "/books/x").json())
    print(c.get(url + "/stats", params={"least": 100}).json())
    print(json.dumps(c.get(url + "/openapi.json").json(), sort_keys=True))


async def more():
    async with httpx.AsyncClient() as c:
        rs = await asyncio.gather(*(c.get(f"{url}/books/{i}") for i in range(1, 21)))
        print([r.json()["title"] for r in rs])
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws") as w:
        for m in "hello", "世界", "bye":
            await w.send(m)
            print(await w.recv())


asyncio.run(more())
server.should_exit = True
t.join()
engine.dispose()
folder.cleanup()
