from typing import Any, Optional, List, Dict
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from app.api import deps
from app.schemas.claim import Claim, ClaimCreate, ClaimUpdate
from app.schemas.poi import PaginatedResponse
from app.schemas.response import ResponseModel
from app.services import claim as claim_service
from app.models.claim import ClaimStatus
from app.services.monitoring import _extract_claims_from_text, _verify_claim_autonomously

router = APIRouter()

@router.get("/", response_model=ResponseModel[PaginatedResponse[Claim]])
def read_claims(db: Session = Depends(deps.get_db), poi_id: Optional[int] = None, skip: int = Query(0, ge=0), limit: int = Query(10, ge=1, le=100), status: Optional[ClaimStatus] = None, search: Optional[str] = None) -> Any:
    results, total = claim_service.get_claims(db, poi_id=poi_id, skip=skip, limit=limit, status=status, search=search)
    return ResponseModel(data=PaginatedResponse(total=total, limit=limit, offset=skip, results=results))

@router.post("/", response_model=ResponseModel[Claim], status_code=status.HTTP_201_CREATED)
def create_claim(*, db: Session = Depends(deps.get_db), claim_in: ClaimCreate, current_user: deps.User = Depends(deps.get_current_admin)) -> Any:
    claim = claim_service.create_claim(db, obj_in=claim_in)
    return ResponseModel(data=claim, message="Claim created successfully")

@router.get("/{id}", response_model=ResponseModel[Claim])
def read_claim(*, db: Session = Depends(deps.get_db), id: int) -> Any:
    claim = claim_service.get_claim(db, id=id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return ResponseModel(data=claim)

@router.put("/{id}", response_model=ResponseModel[Claim])
def update_claim(*, db: Session = Depends(deps.get_db), id: int, claim_in: ClaimUpdate, current_user: deps.User = Depends(deps.get_current_admin)) -> Any:
    claim = claim_service.get_claim(db, id=id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return ResponseModel(data=claim_service.update_claim(db, db_obj=claim, obj_in=claim_in), message="Claim updated")

@router.delete("/{id}", response_model=ResponseModel[Claim])
def delete_claim(*, db: Session = Depends(deps.get_db), id: int, current_user: deps.User = Depends(deps.get_current_admin)) -> Any:
    claim = claim_service.get_claim(db, id=id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return ResponseModel(data=claim_service.delete_claim(db, id=id), message="Claim deleted")

@router.post("/{id}/analyze", response_model=ResponseModel[Claim])
def analyze_claim(*, db: Session = Depends(deps.get_db), id: int, current_user: deps.User = Depends(deps.get_current_admin)) -> Any:
    claim = claim_service.analyze_claim(db, id=id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return ResponseModel(data=claim, message="Analysis complete")
    
@router.delete("/{id}/clear-evidence", response_model=ResponseModel[Claim])
def clear_claim_evidence(*, db: Session = Depends(deps.get_db), id: int, current_user: deps.User = Depends(deps.get_current_admin)) -> Any:
    claim = claim_service.clear_claim_evidence(db, id=id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return ResponseModel(data=claim, message="All evidence cleared")

@router.post("/extract-and-verify", response_model=ResponseModel[List[Claim]])
def extract_and_verify_claims(
    *,
    db: Session = Depends(deps.get_db),
    payload: Dict[str, Any],
    current_user: Any = Depends(deps.get_current_journalist)
) -> Any:
    poi_id = payload.get("poi_id")
    transcript = payload.get("transcript")
    history = payload.get("history")
    if not poi_id or not transcript:
        raise HTTPException(status_code=400, detail="Missing poi_id or transcript")
        
    # Fetch Monitored Subject (POI) metadata for search query resolution context
    from app.models.poi import POI as POIModel
    poi = db.query(POIModel).filter(POIModel.id == poi_id).first()
    
    # Construct a highly rich context block combining the Subject and the recent conversation history
    context_parts = []
    if poi:
        context_parts.append(f"Monitored Subject: {poi.name} ({poi.description or ''})")
    if history:
        # Keep only the last 1000 characters of history to avoid token bloat
        context_parts.append(f"Recent Speech History: ... {history[-1000:]}")
        
    subject_context = " | ".join(context_parts) if context_parts else None
        
    extracted = _extract_claims_from_text(transcript)
    created_claims = []
    
    for item in extracted:
        claim_text = item.get("text")
        quote = item.get("quote")
        if not claim_text:
            continue
            
        # Check if we already have this claim registered for this POI to prevent duplicate storage
        from app.models.claim import Claim as ClaimModel
        from sqlalchemy import func
        import logging
        logger = logging.getLogger("app.api.claims")
        
        existing_claim = db.query(ClaimModel).filter(
            ClaimModel.poi_id == poi_id,
            func.lower(func.trim(ClaimModel.description)) == func.lower(func.trim(claim_text))
        ).first()
        if existing_claim:
            logger.info(f"Skipping duplicate claim storage for POI {poi_id}: '{claim_text}'")
            continue
            
        verification = _verify_claim_autonomously(claim_text, subject_context=subject_context)
        
        from app.models.claim import Claim as ClaimModel
        db_claim = ClaimModel(
            poi_id=poi_id,
            description=claim_text,
            status=ClaimStatus(verification.get("status", "ongoing")),
            confidence=float(verification.get("confidence", 0.5)),
            ai_insight=verification.get("ai_insight", f"Auto-verified from speech quote: '{quote}'")
        )
        db.add(db_claim)
        db.commit()
        db.refresh(db_claim)
        
        from app.models.source import Source as SourceModel
        from app.models.source import SourceType
        db_source = SourceModel(
            claim_id=db_claim.id,
            type=SourceType.MEDIA,
            title="VAA Speech Capture",
            content=f"Exact Vocal Quote: \"{quote}\"",
            credibility_score=1.0,
            tags=["VAA", "Live Auditing"]
        )
        db.add(db_source)
        db.commit()
        
        claim_obj = claim_service.get_claim(db, id=db_claim.id)
        created_claims.append(claim_obj)
        
    return ResponseModel(data=created_claims, message=f"Extracted and audited {len(created_claims)} claims.")
