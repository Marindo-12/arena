# UniPulse Project Instructions

## Project Overview
- **Project:** UniPulse (AI learning companion + secure smart student card)
- **Event:** ARENA BITS | Engineering Cycle | ENSA Khouribga | 5 December
- **Tech Stack:** Python, FastAPI (Backend), Streamlit or Flask + HTML/CSS/JS (Frontend), SQLite (Demo Database).
- **Reference Document:** `UniPulse_Project_Guide.pdf` (Read this file to understand the product requirements, point system, and API endpoints).

## Core Mandatory Workflow
1. **Test-Driven Development (TDD) is strictly required:** 
   - Before writing any feature code, write a failing test first.
   - Run the test and show the failure output.
   - Write the minimal code to make the test pass.
   - Run the test again to show it passes.
   - Refactor if necessary.
2. **Read Before Acting:** Always read the relevant sections of the PDF and check existing files before writing new code.
3. **Focus on the Demo:** Prioritize features that will be shown in the 3-minute pitch (Quiz -> Points -> Passport -> Security Demo).

## Architecture & Data Models
- **Backend API:** FastAPI with JWT session tokens.
- **Database:** SQLite. Tables: `students`, `events`, `transactions`, `quiz_results`, `rewards`, `redemptions`, `nfc_tags`, `passports`, `security_logs`.
- **AI Layer:** LLM API for quiz generation and feedback (French, Arabic, Darija).
- **Security Layer:** 
  - Passwords hashed with bcrypt/argon2.
  - QR tokens rotate every 30-60 seconds (single-use).
  - Hash-chained audit log for every transaction (`prev_hash` -> `hash`).
  - Ed25519 digital signatures for the Skills Passport.

## Design System (Strictly enforce for Frontend)
- **Theme:** Dark mode by default.
- **Colors:** 
  - Midnight Navy `#0B1026` (Backgrounds)
  - Pulse Indigo `#5B5BF0` (Primary buttons, links)
  - Signal Cyan `#22D3EE` (AI, NFC, highlights)
  - Growth Mint `#34D399` (Success, progress)
  - Gold Points `#FBBF24` (Points, rewards)
  - Alert Coral `#FB7185` (Warnings, at-risk)
- **Typography:** 
  - Titles: Poppins or Montserrat Bold (28-36px)
  - Body: Inter Regular (14-16px)
  - Numbers (Points/Scores): Space Grotesk or Inter Bold (32-56px)
- **UI Components:** Cards with 16px radius, soft glows, pill-shaped buttons.

## Required Animations (Day 2 & 3)
- **Points Earned:** Counter rolls up, gold sparkles.
- **Card Display:** Gentle 3D tilt with mouse, light sweep.
- **Rotating QR:** Circular countdown ring around the QR code.
- **NFC Tap:** Cyan ripple waves.
- **Quiz Feedback:** Mint pulse for correct, Coral shake for wrong.
- **Security Demo:** Screen flashes coral on attack, shield icon pulses.

## Day 1 Checklist (Start Here)
1. Create folder structure (`backend/`, `frontend/`, `tests/`, `docs/`).
2. Set up FastAPI boilerplate and SQLite database schema.
3. Implement and test `POST /auth/login` (password hashing).
4. Implement and test `GET /students/{id}/balance`.
5. Implement and test `POST /points/add` (with hash-chained audit log).