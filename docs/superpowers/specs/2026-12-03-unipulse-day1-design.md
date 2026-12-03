# UniPulse Day 1 Design Document

**Date:** 2026-12-03  
**Project:** UniPulse — AI Learning Companion + Secure Smart Student Card  
**Scope:** Day 1 Foundations (3-day hackathon, 2-person team)  
**Author:** You (AI/Data/UI) + Friend (Network/Security/Backend)

---

## 1. Intent & Why

Build the foundational layer for UniPulse so that by end of Day 1:
- The **backend API** serves auth, points, and rotating QR tokens
- The **frontend** can log in, upload a course PDF, generate a quiz via AI, and display the UniPass card with live points
- The **shared data models** ensure type-safe communication between both sides
- **Synthetic data** exists for realistic demos (~30 students, events, quiz history)
- The **hash-chained audit log** proves tamper-evidence from day one

This enables the Day 2 checkpoint: *full flow works once (quiz → points → scan → passport → verification).*

---

## 2. Goals, Non-Goals, Anti-Goals

### Goals (Must Have for Day 1)
- [ ] Shared `unipulse_shared` package with Pydantic models for all entities
- [ ] FastAPI backend with: login (JWT + roles), points CRUD, rotating QR tokens, audit log
- [ ] SQLite database with all tables from the guide
- [ ] Streamlit frontend with: login, student home (UniPass card), quiz generation page
- [ ] PDF → text extraction → Claude API quiz generation (5 questions, difficulty, FR/AR/Darija explanations)
- [ ] Synthetic data script: 30 students, events, quiz results, point transactions
- [ ] API health check + balance endpoint integration test

### Non-Goals (Day 2+)
- Event scan endpoint (friend builds Day 2)
- Skills Passport generation & Ed25519 signing (Day 2)
- Admin/teacher dashboards (Day 2)
- NFC tag reading (bonus)
- Animations beyond basic Streamlit (Day 3 polish)
- Offline scanner queue sync (bonus)

### Anti-Goals (Would Make Demo Fail)
- ❌ Over-engineering abstractions (no repository pattern, no DI container — just functions)
- ❌ Perfect test coverage (happy-path only)
- ❌ Production hardening (rate limiting, CORS config, monitoring)
- ❌ Multiple environments (dev/staging/prod) — one local DB file is fine

---

## 3. Constraints

| Constraint | Detail |
|------------|--------|
| **Time** | Day 1 = ~8 hours coding, 30-min checkpoint with friend |
| **Team** | 2 people, clear ownership split (see §7) |
| **Stack** | Python 3.11+, FastAPI, Streamlit, SQLite, Anthropic Claude API |
| **Demo** | One laptop, local network (phone scanner → laptop IP) |
| **Data** | Synthetic only — no real student data |
| **Auth** | JWT HS256, bcrypt password hash, roles: student/teacher/admin |
| **Security** | QR tokens rotate 30s, HMAC-SHA256, single-use, bound to student+time |

---

## 4. Approaches Considered

| Approach | Description | Trade-off | Decision |
|----------|-------------|-----------|----------|
| **Monorepo + Shared Package** | One repo, `shared/` package imported by both | Single source of truth, easy sync, simple deploy | ✅ **Chosen** |
| Separate Repos + OpenAPI | Two repos, generated clients | Decoupled, but schema drift risk, overkill for 2p/3d | ❌ |
| **Streamlit Frontend** | Python-native, fast data viz, Lottie for animation | Limited 3D/JS control, but fastest build | ✅ **Chosen** |
| Flask + HTML/JS | Full animation control | More work, separate template/static setup | ❌ |
| **SQLite** | File-based, zero config | Not concurrent-write safe (fine for demo) | ✅ **Chosen** |
| PostgreSQL | Production-grade | Setup time, overkill | ❌ |
| **Claude API** | Best FR/AR/Darija, strong reasoning | Requires API key, cost | ✅ **Chosen** |
| OpenAI / Local | Alternatives | Cost or quality trade-off | ❌ |

---

## 5. Technical Design

### 5.1 Shared Models (`unipulse_shared/models.py`)

```python
# Core enums
class Role(str, Enum): student = "student", teacher = "teacher", admin = "admin"
class SourceType(str, Enum): quiz = "quiz", event = "event", project = "project", peer_help = "peer_help", streak = "streak", improvement = "improvement", grade_bonus = "grade_bonus"
class RewardStatus(str, Enum): available = "available", redeemed = "redeemed", expired = "expired"

# Entities
class Student(BaseModel):
    id: str                    # UUID
    name: str
    email: EmailStr
    password_hash: str         # bcrypt
    role: Role
    faculty: str
    year: int
    consent_flags: dict        # {"passport_public": bool, "alerts_to_counselor": bool}
    created_at: datetime

class Event(BaseModel):
    id: str
    title: str
    date: datetime
    points_value: int
    location: str
    organizer: str              # teacher/admin ID
    max_scans: int = 1

class Transaction(BaseModel):
    id: str
    student_id: str
    source_type: SourceType
    source_id: str             # quiz_id, event_id, etc.
    points: int
    timestamp: datetime
    prev_hash: str             # SHA-256 of previous transaction
    hash: str                  # SHA-256(this transaction + prev_hash)

class QuizResult(BaseModel):
    id: str
    student_id: str
    topic: str
    score: int                 # 0-100
    difficulty: str            # easy/medium/hard
    timestamp: datetime
    questions: list[QuizQuestion]
    answers: list[str]

class Reward(BaseModel):
    id: str
    title: str
    cost: int
    stock: int                 # -1 = unlimited
    active: bool

class Redemption(BaseModel):
    id: str
    student_id: str
    reward_id: str
    timestamp: datetime
    status: RewardStatus

class NFCTag(BaseModel):
    id: str
    tag_uid_hash: str          # SHA-256(UID)
    student_id: str
    active: bool
    created_at: datetime

class Passport(BaseModel):
    id: str
    student_id: str
    json_payload: dict         # skills, events, projects, badges
    signature: str             # Ed25519 hex
    issued_at: datetime
```

### 5.2 API Contract (FastAPI — Friend Owns)

| Endpoint | Method | Auth | Request | Response | Owner |
|----------|--------|------|---------|----------|-------|
| `/auth/login` | POST | — | `{email, password}` | `{access_token, token_type, role, student_id}` | Friend |
| `/students/{id}/balance` | GET | JWT | — | `{points: int, history: Transaction[]}` | Friend |
| `/points/add` | POST | JWT (teacher/admin) | `{student_id, source_type, source_id, points}` | `{transaction: Transaction, new_balance: int}` | Friend |
| `/rewards/redeem` | POST | JWT (student) | `{reward_id}` | `{redemption: Redemption, new_balance: int}` | Friend |
| `/card/token` | GET | JWT (student) | — | `{token: str, expires_at: int, qr_svg: str}` | Friend |
| `/scan` | POST | JWT (scanner) | `{token, event_id}` | `{success: bool, points_awarded: int, message: str}` | Friend (Day 2) |
| `/passport/{id}` | GET | JWT | — | `{passport: Passport, qr_svg: str}` | Friend (Day 2) |
| `/verify/{code}` | GET | — | — | `{valid: bool, details: dict}` | Friend (Day 2) |
| `/admin/analytics` | GET | JWT (admin) | — | `{heatmap, at_risk, distributions}` | Friend (Day 2) |
| `/audit/verify` | GET | JWT (admin) | — | `{valid: bool, broken_at: int?}` | Friend |

**QR Token Format:** `HMAC_SHA256(student_id + "|" + timestamp_30s_window, secret)[:16]` — base64url encoded  
**Rotation:** New token every 30s. Server accepts current + previous window (60s grace).  
**Single-use:** Server tracks used token hashes in memory (Redis in prod, `set()` in demo).

### 5.3 Database Schema (SQLite)

```sql
-- All tables match shared models exactly
CREATE TABLE students (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student','teacher','admin')),
    faculty TEXT NOT NULL,
    year INTEGER NOT NULL,
    consent_flags TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE events (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    date TEXT NOT NULL,
    points_value INTEGER NOT NULL,
    location TEXT NOT NULL,
    organizer TEXT NOT NULL,
    max_scans INTEGER DEFAULT 1
);

CREATE TABLE transactions (
    id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL REFERENCES students(id),
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    points INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL UNIQUE
);

CREATE TABLE quiz_results (
    id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL REFERENCES students(id),
    topic TEXT NOT NULL,
    score INTEGER NOT NULL,
    difficulty TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    questions TEXT NOT NULL,      -- JSON
    answers TEXT NOT NULL         -- JSON
);

CREATE TABLE rewards (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    cost INTEGER NOT NULL,
    stock INTEGER NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE redemptions (
    id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL REFERENCES students(id),
    reward_id TEXT NOT NULL REFERENCES rewards(id),
    timestamp TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE nfc_tags (
    id TEXT PRIMARY KEY,
    tag_uid_hash TEXT UNIQUE NOT NULL,
    student_id TEXT NOT NULL REFERENCES students(id),
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE passports (
    id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL REFERENCES students(id),
    json_payload TEXT NOT NULL,
    signature TEXT NOT NULL,
    issued_at TEXT NOT NULL
);

CREATE TABLE security_logs (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,           -- replay, duplicate, failed_login, tamper
    student_id TEXT,
    details TEXT NOT NULL,
    timestamp TEXT NOT NULL
);
```

### 5.4 Security Flows

#### Rotating QR Token
```
Student App                    Backend
    |                             |
    |--- GET /card/token (JWT) -->|
    |<-- {token, expires_at} -----|
    |                             |
    |  [Display QR with token]    |
    |  [Countdown ring: 30s]      |
    |                             |
    |  [Auto-refresh at 25s]      |
    |                             |
Scanner App                   Backend
    |                             |
    |--- POST /scan {token, event_id} -->|
    |<-- {success, points, message} -----|
    |                             |
    |  [Server: verify HMAC, check window, check used_set, check daily cap] |
    |  [Log to security_logs if replay/duplicate] |
```

#### Hash-Chained Audit Log
```
Transaction N:
  prev_hash = hash(Transaction N-1)
  hash = SHA256(student_id + source_type + source_id + points + timestamp + prev_hash)

Verification:
  For each tx in order: recompute hash, compare to stored hash.
  If any mismatch → tampering detected at that index.
```

#### Passport Signing (Day 2)
```
Ed25519 private key (backend only) → sign(json_payload) → signature
Public key → verification page (/verify/{passport_id})
```

---

### 5.5 Frontend Pages (Streamlit — You Own)

| Page | File | Key Components |
|------|------|----------------|
| Login | `pages/login.py` | Centered card, navy bg, gradient glow, role detection |
| Student Home | `pages/student_home.py` | UniPass card (gradient, QR, points counter), today's mission, weak-topic chips, recent activity, next event |
| Quiz | `pages/quiz.py` | PDF upload, difficulty select, one-question-per-screen, progress bar, instant feedback with explanation |
| Progress | `pages/progress.py` | Radar/bar chart per topic, weekly line chart, streak flame |
| Rewards | `pages/rewards.py` | Grid of reward cards, cost, locked/unlocked, redeem modal |
| Passport | `pages/passport.py` | Resume layout, signed seal, skill badges, timeline, QR, Export PDF |
| Teacher Dashboard | `pages/teacher_dashboard.py` | Topic heatmap, at-risk list, message button, weekly report |
| Admin Dashboard | `pages/admin_dashboard.py` | KPIs, engagement, points distribution, security log feed |

**Shared Components (`frontend/components/`):**
- `uni_card.py` — UniPass card with 3D tilt (CSS), points counter animation
- `qr_display.py` — QR code + rotating countdown ring (SVG stroke-dashoffset)
- `animations.py` — CSS keyframes: counter roll-up, mint pulse, coral shake, chart load
- `charts.py` — Plotly wrappers with UniPulse color palette
- `api_client.py` — Async HTTP client with JWT handling, retry, error mapping

---

### 5.6 AI Quiz Generation (You Own)

**Flow:**
```
Student uploads PDF
    ↓
PyPDF2 extracts text (max 10 pages for demo)
    ↓
Prompt sent to Claude API:
  "Generate a 5-question quiz on [topic] at [difficulty].
   Questions: multiple choice, 4 options each.
   Provide explanations in French, Arabic, and Darija.
   Return JSON: {questions: [{question, options[4], correct_index, explanation_fr, explanation_ar, explanation_darija}]}"
    ↓
Parse & validate response
    ↓
Store in session_state → render quiz page
    ↓
On submit: score locally, call POST /points/add, show feedback animation
```

**Prompt Template** (in `frontend/utils/quiz_generator.py`):
```python
QUIZ_PROMPT = """You are a university professor creating a quiz.
Topic: {topic}
Difficulty: {difficulty} (easy/medium/hard)
Language: Provide explanations in French, Arabic, and Darija (Moroccan Arabic).

Generate exactly 5 multiple-choice questions with 4 options each.
Return ONLY valid JSON:
{{
  "questions": [
    {{
      "question": "string",
      "options": ["A", "B", "C", "D"],
      "correct_index": 0-3,
      "explanation_fr": "string",
      "explanation_ar": "string",
      "explanation_darija": "string"
    }}
  ]
}}"""
```

---

### 5.7 Synthetic Data Generator (You Own)

Script: `data/synthetic_data.py` — Run once on Day 1 to populate `unipulse.db`

```python
# 30 students across 3 faculties (GI, GC, GE), 2 years
# 10 events (workshops, hackathons, club meetings)
# Quiz results: 2-5 per student, varied topics, scores 40-95
# Point transactions: quiz + event + streak + peer help
# Rewards: 6 items from guide (coffee, print, workshop seat, study room, badge, NFC)
# NFC tags: 5 students have tags
# 2 passports pre-generated for demo
```

---

## 6. Day 1 Task Breakdown

### You (AI / Data / UI) — ~6 hours

| Task | Acceptance Criteria | Est. |
|------|---------------------|------|
| 1. Create monorepo structure + `unipulse_shared` package | `pip install -e ./shared` works; models import cleanly | 30m |
| 2. Write synthetic data script + run it | `unipulse.db` has 30 students, 10 events, 100+ transactions | 45m |
| 3. Build PDF upload + text extraction | Upload 5-page PDF → text extracted correctly | 30m |
| 4. Implement Claude API quiz generator | Valid JSON returned, 5 questions, 3-language explanations | 60m |
| 5. Build Quiz page (upload → difficulty → questions → feedback) | Full flow works, score calculated, explanations shown | 90m |
| 6. Build Student Home page (UniPass card + points) | Card displays, QR shows, points match API | 60m |
| 7. Build Login page + session management | JWT stored, role-based redirect works | 30m |
| 8. Wire Quiz → Points API (`POST /points/add`) | Quiz completion → points added → balance updates | 30m |
| **Total** | | **~6h** |

### Friend (Network / Security / Backend) — ~6 hours

| Task | Acceptance Criteria | Est. |
|------|---------------------|------|
| 1. FastAPI project + SQLite + SQLAlchemy/Pydantic | `uvicorn backend.main:app --reload` starts, docs at `/docs` | 30m |
| 2. Auth: bcrypt + JWT (HS256) + roles | Login returns token; `/students/me` works with JWT | 60m |
| 3. Points API: `add_points`, `get_balance`, `redeem_reward` | All 3 endpoints work, validation, caps enforced | 90m |
| 4. Hash-chained audit log (write + verify) | `POST /points/add` writes transaction with correct hash; `GET /audit/verify` returns valid | 60m |
| 5. Rotating QR token endpoint (`GET /card/token`) | Returns HMAC token + expiry + QR SVG; rotates every 30s | 60m |
| 6. Security logs (replay, duplicate, failed login) | Failed login logged; replayed token logged | 30m |
| 7. Shared models integration | Backend imports `unipulse_shared.models` | 15m |
| **Total** | | **~5.5h** |

---

### Checkpoint (30 min together)
- [ ] Friend runs backend on `http://localhost:8000`
- [ ] You run frontend on `http://localhost:8501`
- [ ] You log in as student → Student Home shows points = 0
- [ ] You complete a quiz → Points increase → Student Home updates
- [ ] Friend verifies `GET /audit/verify` returns valid

---

## 7. What's Left to the Builder

| Area | Decision | Owner |
|------|----------|-------|
| Exact JWT secret & expiry | `JWT_SECRET = "dev-secret-change-in-prod"`, `ACCESS_TOKEN_EXPIRE_MINUTES = 480` | Friend |
| QR token HMAC secret | `QR_HMAC_SECRET = "qr-secret-dev"` | Friend |
| Points rules (caps, values) | Use guide Table 3 exactly; configurable via `shared/config.py` | Both |
| Claude API key | Env var `ANTHROPIC_API_KEY` | You |
| Database path | `./data/unipulse.db` (relative to repo root) | Both |
| CORS origins | `["http://localhost:8501", "http://127.0.0.1:8501"]` | Friend |
| Port numbers | Backend 8000, Frontend 8501 | Both |

---

## 8. Approval

This design doc covers the Day 1 foundations for UniPulse. Once approved, I'll invoke `superpowers:writing-plans` to create the detailed implementation plan with step-by-step tasks, file paths, and acceptance criteria.

**Approved by:** _______________  
**Date:** _______________