# Mama-G: Maternal & Women's Health AI Assistant

## Project Overview
Mama-G is a maternal and women's health clinical triage, referral, and surveillance platform designed for low-connectivity environments in Akwa Ibom State and across Nigeria. It supports frontline health workers and public health oversight while operating reliably when network access is intermittent or unavailable.

## Core Architecture
- **Offline-First Edge Persistence:** Prioritize local storage (SQLite / SQLCipher and IndexedDB) so triage records, patient intake, and referral queues never block on live network calls. Queue outbound syncs and reconcile conflicts deterministically when connectivity returns.
- **Modular API-First Separation:** Keep backend/API services decoupled from frontend clients (React / Vite / Next.js / Tailwind CSS) and geospatial/surveillance views.
- **Fallback & Escalation Rails:** Support SMS/USSD escalation pathways (such as Infobip SMS/USSD fallback) for low-bandwidth or feature-phone handoffs when data/HTTP channels fail.
- **Surveillance & Governance:** Maintain structured clinical telemetry and referral statuses suitable for facility-to-state visibility (including Akwa Ibom State Ministry of Health / AKSMoH executive surveillance workflows) without exposing sensitive credentials or unencrypted PHI.

## Four-Tier Clinical Triage & Referral Model
1. **Tier 1 — Community / CHEW:** Household and community outreach screening, danger-sign capture, basic maternal/women's health guidance, and initial escalation triggers.
2. **Tier 2 — PHC Midwife:** Primary Health Centre antenatal/postnatal assessment, routine clinical triage, stabilization, and referral decision-making.
3. **Tier 3 — Secondary Care (EmONC):** Emergency Obstetric and Newborn Care handling for acute complications and escalated referrals.
4. **Tier 4 — Tertiary Care:** Specialist intervention, complex case management, and high-level clinical oversight.

## Supported Languages & Localization
- **English**
- **Nigerian Pidgin**
- **Ibibio**
- **Annang**
- **Oron**
- **Ibeno**

Keep clinical prompts, symptom descriptions, and referral instructions clear, respectful, and culturally natural across all supported languages, preserving medical accuracy when translating danger signs.

## Working Conventions for Gemini CLI
- Inspect existing files and environment templates before proposing structural changes or new dependencies.
- Preserve offline-first behavior, local queue durability, and graceful degradation when APIs or network connections are unavailable.
- Never hardcode secrets, API keys, or real patient data; use .env.example or local environment variables.
- Keep diffs focused, well-typed, and easy to test locally on Windows PowerShell.
