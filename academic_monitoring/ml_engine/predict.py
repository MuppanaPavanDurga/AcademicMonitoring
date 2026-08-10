import pickle
import pandas as pd
import warnings
from .models import PredictionResult
from students.models import AcademicRecord

# Suppress the specific UserWarning from sklearn about feature names
warnings.filterwarnings("ignore", category=UserWarning, module="sklearn")

MODEL_PATH = 'ml_engine/student_model.pkl'

def predict_student_risk(student):
    # Load ML model
    try:
        with open(MODEL_PATH, 'rb') as f:
            model = pickle.load(f)
    except Exception as e:
        print(f"Failed to load model: {e}")
        return None

    # Get latest academic record
    record = AcademicRecord.objects.filter(student=student).last()

    if not record:
        return None

    # Prepare input with explicit feature order
    features = ['mid_avg', 'backlog_count', 'attendance', 'latest_result', 'prev_sgpa', 'cgpa']
    
    input_data = pd.DataFrame([{
        'mid_avg': record.mid_sem_marks or 0.0,
        'backlog_count': record.backlogs or 0,
        'attendance': record.attendance_percentage or 0.0,
        'latest_result': record.latest_result if record.latest_result is not None else 1,
        'prev_sgpa': record.previous_sgpa or 0.0,
        'cgpa': record.cgpa or 0.0
    }])
    
    # Ensure columns are in the exact same order as training
    input_data = input_data[features]

    # Predict score
    try:
        predicted_score = model.predict(input_data)[0]
    except Exception as e:
        print(f"Prediction error for {student.roll_no}: {e}")
        return None

    # Risk classification
    if predicted_score >= 75:
        risk = 'Low'
    elif predicted_score >= 50:
        risk = 'Medium'
    else:
        risk = 'High'

    # Save or update prediction result
    PredictionResult.objects.update_or_create(
        student=student,
        defaults={
            'prediction_score': predicted_score,
            'risk_level': risk
        }
    )

    return predicted_score, risk
