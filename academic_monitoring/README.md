# CampusAI: Academic Monitoring & Mentorship Platform

CampusAI is a comprehensive Django-based academic management system designed to track student performance, predict academic risk using ML, and facilitate mentorship between students, faculty, and alumni.

## 🚀 Key Features
- **Role-Based Dashboards:** Specific views for Students, Faculty, HODs, and Alumni.
- **AI-Driven Risk Analysis:** Real-time academic risk assessment (Low, Medium, High) with SHAP explanations.
- **Advanced Attendance Tracking:** Seamless AJAX-based period-wise attendance marking.
- **Alumni-Student Connect:** Mentorship request system with integrated real-time chat.
- **NLP Student Search:** Query student data using natural language (e.g., "CSE A students with CGPA > 8.0").
- **Smart Notifications:** Persistent system alerts and web/mobile push notifications via Firebase (FCM).

## 🛠️ Tech Stack
| Category | Technology |
| :--- | :--- |
| **Backend** | Python 3.x, Django 4.x |
| **Frontend** | Vanilla HTML5, Vanilla CSS3 (Custom Design System), JavaScript (AJAX/Fetch API) |
| **Database** | SQLite3 (Development), PostGIS/PostgreSQL (Production-ready) |
| **Machine Learning** | Scikit-learn, Joblib (Model Serving), SHAP (Explainability) |
| **Notifications** | Firebase Cloud Messaging (FCM) |
| **Search** | Natural Language Processing (NLP Engine) |

## 📐 Database Architecture
The project follows a modular structure with several decoupled apps:

- **`accounts`:** User roles and authentication.
- **`academic_core`:** Foundational units (Departments, Batches, Sections).
- **`students`:** Academic records, attendance logs, semester summaries, and risk data.
- **`faculty`:** Teaching subjects, counseling assignments, and mentorship tracking.
- **`alumni`:** Portal for graduates, mentorship requests, and alumni chat.
- **`hod`:** Administrative oversight and AI-powered data searching.
- **`notifications`:** Multi-channel alerting system.

## 🔄 Data Flow
1. **Data Ingestion:** Faculty or HODs upload academic metrics via CSVs or manual entry.
2. **Metric Recalculation:** Django signals trigger a centralized recalculation of CGPA and cumulative backlogs.
3. **Risk Scoring:** The ML engine periodically evaluates profiles, generating risk levels and AI-backed explanations.
4. **Actionable Insights:** HODs utilize NLP search to identify trends; Faculty use these insights for targeted counseling.
5. **Real-time Interaction:** Students and Faculty/Alumni communicate through the mentorship chat, with events triggering push notifications.

---
*Created with ❤️ for Academic Excellence.*
