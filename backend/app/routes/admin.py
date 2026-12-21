import json
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.database.session import get_db
from app.models.user import User
from app.models.item import Item
from app.models.match import Match
from app.models.claim import Claim, RecoveryCase, EvaluationPair
from app.ai.text_matcher import compute_text_similarity, combine_item_text, TEXT_SCORER_VERSION
from app.ai.matching_scoring import score_candidate
from app.services.matching_service import normalize_compatible_embedding, exact_cosine_similarity
from app.ai.image_extractor import MobileNetFeatureExtractor
from app.config import settings
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/admin", tags=["Admin"])

class LabelPair(BaseModel):
    lost_item_id: int
    found_item_id: int
    label: int = Field(ge=0, le=1)
    split: str = Field(default="validation", pattern="^(validation|test)$")

def require_admin(user: User = Depends(get_current_user)):
    if not user.is_admin:
        raise HTTPException(403, "Administrator role required")
    return user

@router.get("/analytics")
def analytics(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    students = db.query(User).count()
    lost = db.query(Item).filter(Item.type == "LOST").count()
    found = db.query(Item).filter(Item.type == "FOUND").count()
    pending = db.query(Match).filter(Match.status == "PENDING").count()
    accepted = db.query(Match).filter(Match.status == "ACCEPTED").count()
    rejected = db.query(Match).filter(Match.status == "REJECTED").count()
    active_claims = db.query(Claim).filter(Claim.status == "PENDING").count()
    recovery = db.query(RecoveryCase).all()
    recovered = [r for r in recovery if r.returned_at]
    avg_hours = sum((r.returned_at-r.created_at).total_seconds()/3600 for r in recovered)/len(recovered) if recovered else None
    categories = db.query(Item.category, func.count(Item.id)).filter(Item.category.isnot(None)).group_by(Item.category).order_by(func.count(Item.id).desc()).limit(10).all()
    locations = db.query(Item.campus_location, func.count(Item.id)).group_by(Item.campus_location).order_by(func.count(Item.id).desc()).limit(10).all()
    report_rows = db.query(Item.created_at).all()
    def monthly(rows):
        counts={}
        for row in rows:
            key=row[0].strftime("%Y-%m"); counts[key]=counts.get(key,0)+1
        return [{"month":k,"count":counts[k]} for k in sorted(counts)]
    return {"students":students,"lost_reports":lost,"found_reports":found,"pending_matches":pending,"accepted_matches":accepted,"rejected_matches":rejected,"active_claims":active_claims,"recovered_items":len(recovered),"recovery_rate":len(recovered)/len(recovery) if recovery else None,"average_recovery_hours":avg_hours,"top_categories":[{"category":k,"count":v} for k,v in categories],"top_locations":[{"location":k,"count":v} for k,v in locations],"monthly_reports":monthly(report_rows),"monthly_recoveries":monthly([(r.returned_at,) for r in recovered])}

@router.get("/users")
def users(_:User=Depends(require_admin),db:Session=Depends(get_db),page:int=Query(1,ge=1),limit:int=Query(25,ge=1,le=100)):
    q=db.query(User); return {"items":[{"id":u.id,"full_name":u.full_name,"email":u.email,"is_admin":u.is_admin,"created_at":u.created_at} for u in q.order_by(User.id.desc()).offset((page-1)*limit).limit(limit).all()],"total":q.count(),"page":page,"limit":limit}

@router.get("/reports")
def reports(_:User=Depends(require_admin),db:Session=Depends(get_db),page:int=Query(1,ge=1),limit:int=Query(25,ge=1,le=100),type:str|None=None):
    q=db.query(Item)
    if type in ("LOST","FOUND"): q=q.filter(Item.type==type)
    return {"items":[{"id":x.id,"user_id":x.user_id,"type":x.type,"title":x.title,"category":x.category,"campus_location":x.campus_location,"status":x.status} for x in q.order_by(Item.id.desc()).offset((page-1)*limit).limit(limit).all()],"total":q.count(),"page":page,"limit":limit}

@router.get("/matches")
def matches(_:User=Depends(require_admin),db:Session=Depends(get_db),page:int=Query(1,ge=1),limit:int=Query(25,ge=1,le=100)):
    q=db.query(Match); return {"items":[{"id":m.id,"lost_item_id":m.lost_item_id,"found_item_id":m.found_item_id,"score":m.similarity_score,"status":m.status} for m in q.order_by(Match.id.desc()).offset((page-1)*limit).limit(limit).all()],"total":q.count(),"page":page,"limit":limit}

@router.get("/claims")
def claims(_:User=Depends(require_admin),db:Session=Depends(get_db),page:int=Query(1,ge=1),limit:int=Query(25,ge=1,le=100)):
    q=db.query(Claim); return {"items":[{"id":c.id,"item_id":c.item_id,"claimant_id":c.claimant_id,"reviewer_id":c.reviewer_id,"status":c.status,"verification_passed":bool(c.verification_passed),"reviewer_note":c.reviewer_note} for c in q.order_by(Claim.id.desc()).offset((page-1)*limit).limit(limit).all()],"total":q.count(),"page":page,"limit":limit}

@router.get("/recovery")
def recovery(_:User=Depends(require_admin),db:Session=Depends(get_db),page:int=Query(1,ge=1),limit:int=Query(25,ge=1,le=100)):
    q=db.query(RecoveryCase); return {"items":[{"id":r.id,"claim_id":r.claim_id,"status":r.status,"created_at":r.created_at,"returned_at":r.returned_at} for r in q.order_by(RecoveryCase.id.desc()).offset((page-1)*limit).limit(limit).all()],"total":q.count(),"page":page,"limit":limit}

@router.put("/reports/{item_id}/resolve")
def resolve_report(item_id:int,_:User=Depends(require_admin),db:Session=Depends(get_db)):
    item=db.query(Item).filter(Item.id==item_id).first()
    if not item: raise HTTPException(404,"Report not found")
    if item.status=="RESOLVED": raise HTTPException(409,"Report already resolved")
    item.status="RESOLVED"; db.commit(); return {"id":item.id,"status":item.status}

@router.post("/evaluation/pairs", status_code=201)
def add_evaluation_pair(payload:LabelPair, admin_user:User=Depends(require_admin), db:Session=Depends(get_db)):
    lost=db.query(Item).filter(Item.id==payload.lost_item_id,Item.type=="LOST").first()
    found=db.query(Item).filter(Item.id==payload.found_item_id,Item.type=="FOUND").first()
    if not lost or not found: raise HTTPException(422,"Pair must reference one existing LOST and one existing FOUND report")
    try:
        # Offline evaluation must use the same verified feature space as live retrieval.
        same_model = lost.embedding_model == found.embedding_model == MobileNetFeatureExtractor.EMBEDDING_MODEL_ID
        a_raw=np.asarray(json.loads(lost.embedding or "[]"),dtype="float32")
        b_raw=np.asarray(json.loads(found.embedding or "[]"),dtype="float32")
        a=normalize_compatible_embedding(a_raw, MobileNetFeatureExtractor.EMBEDDING_MODEL_ID,
                                         lost.embedding_model if same_model else None, 576)
        b=normalize_compatible_embedding(b_raw, MobileNetFeatureExtractor.EMBEDDING_MODEL_ID,
                                         found.embedding_model if same_model else None, 576)
        image=exact_cosine_similarity(a,b)
    except (ValueError,TypeError): image=0.0
    text=compute_text_similarity(combine_item_text(lost.title, lost.description),
                                 combine_item_text(found.title, found.description))
    _, combined=score_candidate(image,text)
    pair=EvaluationPair(lost_item_id=lost.id,found_item_id=found.id,label=payload.label,split=payload.split,
                        image_score=image,text_score=text,combined_score=combined,threshold=settings.MATCH_THRESHOLD,created_by=admin_user.id)
    pair.text_scorer_version=TEXT_SCORER_VERSION
    db.add(pair); db.commit(); db.refresh(pair)
    return {"id":pair.id,"split":pair.split,"label":pair.label,"image_score":pair.image_score,"text_score":pair.text_score,"text_scorer_version":pair.text_scorer_version,"combined_score":pair.combined_score,"threshold":pair.threshold}

@router.get("/evaluation/metrics")
def evaluation_metrics(_:User=Depends(require_admin),db:Session=Depends(get_db)):
    all_test_pairs=db.query(EvaluationPair).filter(EvaluationPair.split=="test").all()
    pairs=[p for p in all_test_pairs if p.text_scorer_version==TEXT_SCORER_VERSION]
    if not pairs or len({p.label for p in pairs})<2:
        return {"available":False,"message":"Current-scorer test metrics require labeled test pairs containing both genuine matches and non-matches.","test_pairs":len(pairs),"excluded_legacy_pairs":len(all_test_pairs)-len(pairs),"text_scorer_version":TEXT_SCORER_VERSION}
    methods={"image":lambda p:p.image_score,"text":lambda p:p.text_score,"combined":lambda p:p.combined_score}
    result={}
    for name,score_fn in methods.items():
        tp=fp=tn=fn=0
        by_query={}
        for pair in pairs:
            predicted=score_fn(pair)>=pair.threshold
            tp+=int(predicted and pair.label==1); fp+=int(predicted and pair.label==0)
            tn+=int(not predicted and pair.label==0); fn+=int(not predicted and pair.label==1)
            by_query.setdefault(pair.lost_item_id,[]).append(pair)
        precision=tp/(tp+fp) if tp+fp else 0.0; recall=tp/(tp+fn) if tp+fn else 0.0
        f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
        hits=total_relevant=0; precision_values=[]
        for group in by_query.values():
            ordered=sorted(group,key=lambda p:(-score_fn(p),p.found_item_id))
            top=ordered[:5]; top_hits=sum(p.label==1 for p in top)
            hits+=top_hits; total_relevant+=sum(p.label==1 for p in group)
            precision_values.append(top_hits/min(5,len(group)))
        result[name]={"precision":precision,"recall":recall,"f1":f1,"accuracy":(tp+tn)/len(pairs),"confusion_matrix":{"tp":tp,"fp":fp,"fn":fn,"tn":tn},"precision_at_5":sum(precision_values)/len(precision_values) if precision_values else 0.0,"recall_at_5":hits/total_relevant if total_relevant else 0.0,"scores":[score_fn(p) for p in pairs]}
    return {"available":True,"split":"test","test_pairs":len(pairs),"excluded_legacy_pairs":len(all_test_pairs)-len(pairs),"text_scorer_version":TEXT_SCORER_VERSION,"metrics":result}
