import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database.base import Base
from app.database.session import get_db
from app.models.user import User
from app.models.item import Item
from app.models.claim import EvaluationPair
import app.models.match, app.models.contact, app.models.notification
from app.routes.admin import router
from app.utils.security import get_current_user
from app.ai.text_matcher import combine_item_text, compute_text_similarity

@pytest.fixture
def admin_api():
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool); Base.metadata.create_all(engine)
    db=sessionmaker(bind=engine)(); admin=User(full_name="A",email="a@x.invalid",password_hash="x",is_admin=True); student=User(full_name="S",email="s@x.invalid",password_hash="x")
    db.add_all([admin,student]); db.commit()
    lost=Item(user_id=student.id,type="LOST",title="Red bottle",description="red bottle",image_path="lost.jpg",campus_location="Library")
    found=Item(user_id=admin.id,type="FOUND",title="Red bottle",description="red bottle",image_path="found.jpg",campus_location="Library")
    db.add_all([lost,found]); db.commit(); db.refresh(lost); db.refresh(found)
    app=FastAPI();app.include_router(router); current={"user":student}
    def override_db():
        yield db
    app.dependency_overrides[get_db]=override_db;app.dependency_overrides[get_current_user]=lambda:current["user"]
    client=TestClient(app); yield client,db,admin,student,lost,found,current
    client.close();db.close();Base.metadata.drop_all(engine);engine.dispose()

def test_admin_endpoint_forbidden_to_student(admin_api):
    client,*_=admin_api
    assert client.get("/api/admin/analytics").status_code==403

def test_admin_analytics_uses_database_counts(admin_api):
    client,db,admin,student,lost,found,current=admin_api;current["user"]=admin
    result=client.get("/api/admin/analytics")
    assert result.status_code==200 and result.json()["students"]==2
    assert result.json()["lost_reports"]==1 and result.json()["found_reports"]==1

def test_labeled_test_metrics_require_both_classes_and_are_real(admin_api):
    client,db,admin,student,lost,found,current=admin_api;current["user"]=admin
    first=client.post("/api/admin/evaluation/pairs",json={"lost_item_id":lost.id,"found_item_id":found.id,"label":1,"split":"test"})
    assert first.status_code==201
    expected_text=compute_text_similarity(combine_item_text(lost.title,lost.description),
                                          combine_item_text(found.title,found.description))
    assert first.json()["text_score"]==pytest.approx(expected_text)
    assert client.get("/api/admin/evaluation/metrics").json()["available"] is False
    # Add a genuine labeled negative pair by pairing this lost report with another found record.
    second_found=Item(user_id=admin.id,type="FOUND",title="Keys",description="keys",image_path="keys.jpg",campus_location="Canteen");db.add(second_found);db.commit();db.refresh(second_found)
    second=client.post("/api/admin/evaluation/pairs",json={"lost_item_id":lost.id,"found_item_id":second_found.id,"label":0,"split":"test"})
    assert second.status_code==201
    assert second.json()["text_scorer_version"]
    db.add(EvaluationPair(lost_item_id=lost.id,found_item_id=found.id,label=0,split="test",created_by=admin.id))
    db.commit()  # historical pair with no scorer-version provenance
    metrics=client.get("/api/admin/evaluation/metrics").json()
    assert metrics["available"] is True and metrics["test_pairs"]==2
    assert metrics["excluded_legacy_pairs"]==1
    assert sum(metrics["metrics"]["combined"]["confusion_matrix"].values())==2
