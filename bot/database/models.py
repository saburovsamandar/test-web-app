from sqlalchemy import Column, Integer, String, Boolean, BigInteger,Text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

engine = create_async_engine("sqlite+aiosqlite:///database.db")
async_session = async_sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    tg_id = Column(BigInteger, unique=True)
    full_name = Column(String)
    phone = Column(String)
    is_finished = Column(Boolean, default=False) # BLOKLANGAN YOKI TUGATGAN

class Question(Base):
    __tablename__ = "questions"
    id = Column(Integer, primary_key=True)
    reading_text = Column(Text, nullable=True)
    text = Column(String)
    options = Column(String)
    correct_answer = Column(String)

class Result(Base):
    __tablename__ = "results"
    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger)
    name = Column(String)
    score = Column(Integer)
    total = Column(Integer)

class Setting(Base):
    __tablename__ = "settings"
    id = Column(Integer, primary_key=True)
    test_duration = Column(Integer, default=15)

async def db_main():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)