"""
Media upload endpoint with inline BackgroundTasks-based transcription.
Replaces Celery task with FastAPI BackgroundTasks.
"""
import os
import uuid
import logging
from typing import Any, Optional, List
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, BackgroundTasks, Query
from sqlalchemy.orm import Session
from app.api import deps
from app.schemas.media import Media
from app.schemas.response import ResponseModel
from app.services import media as media_service
from app.models.media import MediaType
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.media import Media as MediaModel

router = APIRouter()
logger = logging.getLogger(__name__)

# Allowed upload extensions, grouped by resulting media type.
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
VIDEO_EXTS = {'.mp4', '.avi', '.mov', '.mkv', '.webm'}
AUDIO_EXTS = {'.mp3', '.wav', '.m4a', '.ogg', '.flac'}
PDF_EXTS = {'.pdf'}
ALLOWED_MEDIA_EXTS = IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS | PDF_EXTS


async def _save_upload(file: UploadFile, allowed_exts: set) -> tuple:
    """
    Validate extension, stream the upload to disk in chunks (bounded memory),
    and enforce the configured max size. Returns (file_path, filename, ext).
    """
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext or 'unknown'}'.",
        )

    upload_dir = settings.UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    filename = f"{uuid.uuid4()}{ext}"
    file_path = os.path.join(upload_dir, filename)

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    size = 0
    try:
        with open(file_path, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds the {settings.MAX_UPLOAD_SIZE_MB} MB limit.",
                    )
                f.write(chunk)
    except HTTPException:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise

    return file_path, filename, ext


def _transcribe_media_background(media_id: int, file_path: str):
    """
    Synchronous background task: transcribes audio/video using OpenAI Whisper,
    then extracts claims using GPT. Runs in a thread pool via BackgroundTasks.
    """
    db = SessionLocal()
    try:
        import openai
        import speech_recognition as sr

        media_obj = db.query(MediaModel).filter_by(id=media_id).first()
        if not media_obj:
            return

        # Extract/Convert to WAV for SpeechRecognition
        wav_path = file_path + ".wav"
        try:
            # MoviePy 2.x import
            try:
                from moviepy import VideoFileClip, AudioFileClip
            except ImportError:
                from moviepy.editor import VideoFileClip, AudioFileClip
            
            if file_path.lower().endswith(('.mp4', '.avi', '.mov', '.mkv', '.webm')):
                clip = VideoFileClip(file_path)
                clip.audio.write_audiofile(wav_path, codec='pcm_s16le')
                clip.close()
            else:
                clip = AudioFileClip(file_path)
                clip.write_audiofile(wav_path, codec='pcm_s16le')
                clip.close()
        except Exception as e:
            logger.error(f"Media conversion failed: {e}")
            media_obj.transcription_status = "error: extraction"
            db.commit()
            return

        # Transcribe using SpeechRecognition (Google Free API)
        try:
            recognizer = sr.Recognizer()
            with sr.AudioFile(wav_path) as source:
                audio_data = recognizer.record(source)
                transcript = recognizer.recognize_google(audio_data)
        except Exception as e:
            logger.error(f"SpeechRecognition failed: {e}")
            # Fallback to empty transcript but continue for OpenAI if possible? 
            # No, if transcription fails, we can't extract claims.
            media_obj.transcription_status = "error: transcription"
            db.commit()
            return

        # Extract claims with GPT
        claims_text = ""
        try:
            client = openai.OpenAI(api_key=settings.OPENAI_API_KEY.strip())
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a fact-checking assistant. Extract specific factual claims from the following transcript. Output only a numbered list."},
                    {"role": "user", "content": transcript}
                ]
            )
            claims_text = response.choices[0].message.content
        except Exception as e:
            logger.error(f"OpenAI extraction failed: {e}")

        final_text = f"TRANSCRIPTION:\n{transcript}"
        if claims_text:
            final_text += f"\n\nEXTRACTED CLAIMS:\n{claims_text}"

        media_obj.transcription_text = final_text
        media_obj.transcription_status = "completed"
        db.commit()

        # Cleanup wav
        if os.path.exists(wav_path):
            os.remove(wav_path)

    except Exception as e:
        logger.error(f"Background transcription error: {e}")
    finally:
        db.close()


def _analyze_media_background(media_id: int, file_path: str, media_type: str):
    """
    On-demand AI extraction for an existing media file.
    - video/audio: Whisper → GPT claim extraction
    - image: GPT-4o vision → claim extraction
    - pdf: PyMuPDF text → GPT claim extraction (fallback: mark unsupported)
    """
    db = SessionLocal()
    try:
        media_obj = db.query(MediaModel).filter_by(id=media_id).first()
        if not media_obj:
            return

        media_obj.transcription_status = "processing"
        db.commit()

        import openai
        client = openai.OpenAI(api_key=settings.OPENAI_API_KEY.strip())

        if media_type in ("video", "audio"):
            import speech_recognition as sr

            wav_path = file_path + ".wav"
            try:
                try:
                    from moviepy import VideoFileClip, AudioFileClip
                except ImportError:
                    from moviepy.editor import VideoFileClip, AudioFileClip

                if file_path.lower().endswith(('.mp4', '.avi', '.mov', '.mkv', '.webm')):
                    clip = VideoFileClip(file_path)
                    clip.audio.write_audiofile(wav_path, codec='pcm_s16le')
                    clip.close()
                else:
                    clip = AudioFileClip(file_path)
                    clip.write_audiofile(wav_path, codec='pcm_s16le')
                    clip.close()
            except Exception as e:
                logger.error(f"[analyze] Media conversion failed: {e}")
                media_obj.transcription_status = "error: extraction"
                db.commit()
                return

            try:
                recognizer = sr.Recognizer()
                with sr.AudioFile(wav_path) as source:
                    audio_data = recognizer.record(source)
                    transcript = recognizer.recognize_google(audio_data)
            except Exception as e:
                logger.error(f"[analyze] SpeechRecognition failed: {e}")
                media_obj.transcription_status = "error: transcription"
                db.commit()
                return

            claims_text = ""
            try:
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a fact-checking assistant. Extract specific factual claims from the following transcript. Output only a numbered list."},
                        {"role": "user", "content": transcript}
                    ]
                )
                claims_text = response.choices[0].message.content
            except Exception as e:
                logger.error(f"[analyze] OpenAI extraction failed: {e}")

            final_text = f"TRANSCRIPTION:\n{transcript}"
            if claims_text:
                final_text += f"\n\nEXTRACTED CLAIMS:\n{claims_text}"

            if os.path.exists(wav_path):
                os.remove(wav_path)

        elif media_type == "image":
            import base64
            try:
                with open(file_path, "rb") as img_file:
                    img_b64 = base64.b64encode(img_file.read()).decode("utf-8")

                ext = os.path.splitext(file_path)[1].lower().lstrip(".")
                mime_map = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}
                mime = mime_map.get(ext, "image/jpeg")

                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": "You are a fact-checking assistant. Examine this image and extract any specific factual claims visible (text, captions, headlines, quotes, statistics). Output a numbered list of factual claims. If no factual claims are visible, describe what is shown."},
                                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{img_b64}"}}
                            ]
                        }
                    ],
                    max_tokens=1000
                )
                claims_text = response.choices[0].message.content
                final_text = f"IMAGE ANALYSIS:\n{claims_text}"
                # Reformat so the UI claim-promotion logic finds EXTRACTED CLAIMS section
                if claims_text and any(line.strip().startswith(tuple("123456789")) for line in claims_text.split("\n")):
                    final_text = f"TRANSCRIPTION:\n[Visual content — see extracted claims below]\n\nEXTRACTED CLAIMS:\n{claims_text}"
            except Exception as e:
                logger.error(f"[analyze] GPT vision failed: {e}")
                media_obj.transcription_status = "error: vision"
                db.commit()
                return

        elif media_type == "pdf":
            try:
                import fitz  # PyMuPDF
                doc = fitz.open(file_path)
                text = "\n".join(page.get_text() for page in doc)
                doc.close()

                if not text.strip():
                    raise ValueError("Empty PDF text")

                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a fact-checking assistant. Extract specific factual claims from the following document. Output only a numbered list."},
                        {"role": "user", "content": text[:8000]}
                    ]
                )
                claims_text = response.choices[0].message.content
                final_text = f"TRANSCRIPTION:\n{text[:2000]}...\n\nEXTRACTED CLAIMS:\n{claims_text}"
            except ImportError:
                final_text = "PDF extraction requires PyMuPDF. Install with: pip install pymupdf"
                media_obj.transcription_text = final_text
                media_obj.transcription_status = "error: missing dependency"
                db.commit()
                return
            except Exception as e:
                logger.error(f"[analyze] PDF extraction failed: {e}")
                media_obj.transcription_status = "error: pdf"
                db.commit()
                return
        else:
            final_text = "Unsupported media type for AI extraction."

        media_obj.transcription_text = final_text
        media_obj.transcription_status = "completed"
        db.commit()

    except Exception as e:
        logger.error(f"[analyze] Background analysis error: {e}")
        try:
            media_obj = db.query(MediaModel).filter_by(id=media_id).first()
            if media_obj:
                media_obj.transcription_status = "error"
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


@router.post("/{id}/analyze", response_model=ResponseModel[Media])
def analyze_media_on_demand(
    *,
    db: Session = Depends(deps.get_db),
    id: int,
    background_tasks: BackgroundTasks,
    current_user: Any = Depends(deps.get_current_journalist),
) -> Any:
    """Trigger on-demand AI extraction for an existing media file."""
    media = media_service.get_media(db, id=id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")

    # Resolve the actual file path on disk
    file_url = media.file_url  # e.g. "/uploads/somefile.mp4"
    # Strip leading slash and join with CWD
    relative_path = file_url.lstrip("/")
    file_path = os.path.join(os.getcwd(), relative_path)

    if not os.path.exists(file_path):
        raise HTTPException(status_code=422, detail=f"Media file not found on disk: {relative_path}")

    if not settings.OPENAI_API_KEY or not settings.OPENAI_API_KEY.strip():
        raise HTTPException(status_code=503, detail="OpenAI API key not configured")

    # Mark as processing immediately
    media.transcription_status = "processing"
    db.commit()
    db.refresh(media)

    background_tasks.add_task(_analyze_media_background, media.id, file_path, media.type.value if hasattr(media.type, "value") else str(media.type))

    return ResponseModel(data=media, message="AI extraction started")


@router.get("/recent", response_model=ResponseModel[List[Media]])
def get_recent_media(
    *, 
    db: Session = Depends(deps.get_db), 
    limit: int = Query(20, ge=1, le=100),
    current_user: Any = Depends(deps.get_current_journalist)
) -> Any:
    """Get the most recently uploaded media files."""
    media_list = db.query(MediaModel).order_by(MediaModel.id.desc()).limit(limit).all()
    return ResponseModel(data=media_list)


@router.post("/upload", response_model=ResponseModel[Media], status_code=status.HTTP_201_CREATED)
async def upload_media(
    *,
    db: Session = Depends(deps.get_db),
    claim_id: Optional[int] = Form(None),
    file: UploadFile = File(...),
    current_user: Any = Depends(deps.get_current_journalist),
    background_tasks: BackgroundTasks,
) -> Any:
    """Upload a media file. Video/audio files will be transcribed in the background."""
    file_path, filename, ext = await _save_upload(file, ALLOWED_MEDIA_EXTS)
    upload_dir = settings.UPLOAD_DIR

    # Determine media type
    if ext in IMAGE_EXTS:
        media_type = MediaType.IMAGE
    elif ext in VIDEO_EXTS:
        media_type = MediaType.VIDEO
    elif ext in AUDIO_EXTS:
        media_type = MediaType.AUDIO
    else:  # ext in PDF_EXTS (already validated by _save_upload)
        media_type = MediaType.PDF

    from app.schemas.media import MediaCreate
    media_in = MediaCreate(
        claim_id=claim_id,
        file_url=f"/{upload_dir}/{filename}",
        type=media_type,
        transcription_status="processing" if media_type in [MediaType.VIDEO, MediaType.AUDIO] else "completed"
    )
    media_obj = media_service.create_media(db, obj_in=media_in)

    # Kick off background transcription for video/audio
    if media_type in [MediaType.VIDEO, MediaType.AUDIO]:
        background_tasks.add_task(_transcribe_media_background, media_obj.id, file_path)

    return ResponseModel(data=media_obj, message="File uploaded successfully")


@router.get("/{id}", response_model=ResponseModel[Media])
def get_media(
    *,
    db: Session = Depends(deps.get_db),
    id: int,
    current_user: Any = Depends(deps.get_current_user),
) -> Any:
    media = media_service.get_media(db, id=id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    return ResponseModel(data=media)


@router.delete("/{id}")
def delete_media(*, db: Session = Depends(deps.get_db), id: int, current_user: Any = Depends(deps.get_current_journalist)) -> Any:
    media = media_service.get_media(db, id=id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    media_service.delete_media(db, id=id)
    return ResponseModel(data=None, message="Media deleted")


def _fact_check_video_background(media_id: int, file_path: str, poi_id: int, custom_context: Optional[str] = None):
    """
    Background worker that converts video, transcribes, extracts claims,
    and runs pronoun-resolved OSINT fact checking on each claim.
    """
    db = SessionLocal()
    try:
        import openai
        import speech_recognition as sr
        from app.models.poi import POI as POIModel
        from app.models.claim import Claim as ClaimModel, ClaimStatus
        from app.models.source import Source as SourceModel, SourceType
        from app.services.monitoring import _extract_claims_from_text, _verify_claim_autonomously
        from sqlalchemy import func

        media_obj = db.query(MediaModel).filter_by(id=media_id).first()
        if not media_obj:
            return

        # 1. Convert video/audio to WAV for SpeechRecognition
        wav_path = file_path + ".wav"
        try:
            try:
                from moviepy import VideoFileClip, AudioFileClip
            except ImportError:
                from moviepy.editor import VideoFileClip, AudioFileClip
            
            if file_path.lower().endswith(('.mp4', '.avi', '.mov', '.mkv', '.webm')):
                clip = VideoFileClip(file_path)
                clip.audio.write_audiofile(wav_path, codec='pcm_s16le')
                clip.close()
            else:
                clip = AudioFileClip(file_path)
                clip.write_audiofile(wav_path, codec='pcm_s16le')
                clip.close()
        except Exception as e:
            logger.error(f"Media conversion failed: {e}")
            media_obj.transcription_status = "error: extraction"
            db.commit()
            return

        # 2. Transcribe using SpeechRecognition (Google Free API)
        try:
            recognizer = sr.Recognizer()
            with sr.AudioFile(wav_path) as source:
                audio_data = recognizer.record(source)
                transcript = recognizer.recognize_google(audio_data)
        except Exception as e:
            logger.error(f"SpeechRecognition failed: {e}")
            media_obj.transcription_status = "error: transcription"
            db.commit()
            return

        # Save transcription to media object
        media_obj.transcription_text = transcript
        media_obj.transcription_status = "completed"
        db.commit()

        # 3. Retrieve POI context to resolve pronouns/subjects
        poi = db.query(POIModel).filter(POIModel.id == poi_id).first()
        if poi and poi.name == "Separate Scan":
            poi_context = f"Context/Topic: {custom_context}" if custom_context else None
        else:
            poi_context = f"Monitored Subject: {poi.name} ({poi.description or ''})" if poi else None

        # 4. Extract claims and direct quotes using GPT-4o-mini
        extracted = _extract_claims_from_text(transcript)
        seen_claims = set()

        # 5. Verify each extracted claim and save it to the DB
        for item in extracted:
            claim_text = item.get("text")
            quote = item.get("quote")
            if not claim_text:
                continue

            # Prevent duplicate claims in the same session
            norm_text = claim_text.strip().lower()
            if norm_text in seen_claims:
                continue
            seen_claims.add(norm_text)

            # Skip duplicate claims in the DB for this POI
            existing_claim = db.query(ClaimModel).filter(
                ClaimModel.poi_id == poi_id,
                func.lower(func.trim(ClaimModel.description)) == func.lower(func.trim(claim_text))
            ).first()
            if existing_claim:
                continue

            # Run dynamic OSINT verification
            verification = _verify_claim_autonomously(claim_text, subject_context=poi_context)

            # Save the verified claim in the database
            db_claim = ClaimModel(
                poi_id=poi_id,
                description=claim_text,
                status=ClaimStatus(verification.get("status", "ongoing")),
                confidence=float(verification.get("confidence", 0.5)),
                ai_insight=verification.get("ai_insight", f"Extracted from speech video quote: '{quote}'")
            )
            db.add(db_claim)
            db.commit()
            db.refresh(db_claim)

            # Link the source and save reference to the uploaded video file
            db_source = SourceModel(
                claim_id=db_claim.id,
                type=SourceType.MEDIA,
                title=f"Video Upload Segment - {poi.name if poi else 'Speaker'}",
                content=f"Exact Vocal Quote: \"{quote}\"",
                credibility_score=0.95
            )
            db.add(db_source)
            db.commit()

        # Cleanup wav
        if os.path.exists(wav_path):
            os.remove(wav_path)

    except Exception as e:
        logger.error(f"Background video fact check error: {e}")
    finally:
        db.close()


@router.post("/fact-check-video", response_model=ResponseModel[Media], status_code=status.HTTP_201_CREATED)
async def fact_check_video(
    *,
    db: Session = Depends(deps.get_db),
    file: UploadFile = File(...),
    poi_id: int = Form(...),
    custom_context: Optional[str] = Form(None),
    current_user: Any = Depends(deps.get_current_journalist),
    background_tasks: BackgroundTasks,
) -> Any:
    """Upload a video and fact-check what was said by the speaker using the provided context."""
    file_path, filename, ext = await _save_upload(file, VIDEO_EXTS | AUDIO_EXTS)
    upload_dir = settings.UPLOAD_DIR

    from app.schemas.media import MediaCreate
    media_in = MediaCreate(
        file_url=f"/{upload_dir}/{filename}",
        type=MediaType.VIDEO if ext in VIDEO_EXTS else MediaType.AUDIO,
        transcription_status="processing"
    )
    media_obj = media_service.create_media(db, obj_in=media_in)

    # If separate scan, resolve to the special POI
    if poi_id == 0:
        from app.models.poi import POI as POIModel
        poi = db.query(POIModel).filter(POIModel.name == "Separate Scan").first()
        if not poi:
            poi = POIModel(
                name="Separate Scan",
                description="General non-subject associated media fact-checking and separate scans."
            )
            db.add(poi)
            db.commit()
            db.refresh(poi)
        poi_id = poi.id

    # Schedule background transcription and OSINT fact-checking task
    background_tasks.add_task(_fact_check_video_background, media_obj.id, file_path, poi_id, custom_context)

    return ResponseModel(data=media_obj, message="Video fact-checking pipeline initialized.")
