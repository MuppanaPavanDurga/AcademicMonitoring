from django.core.management.base import BaseCommand
import pandas as pd
import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report
import os
from django.conf import settings

class Command(BaseCommand):
    help = "Train academic risk prediction model using enhanced dataset"

    def handle(self, *args, **kwargs):
        # Path to dataset
        dataset_path = os.path.join(settings.BASE_DIR, 'datasets', 'enhanced_student_risk_data.csv')
        
        if not os.path.exists(dataset_path):
            self.stdout.write(self.style.ERROR(f"Dataset not found at {dataset_path}"))
            return

        self.stdout.write(f"Loading dataset from {dataset_path}...")
        
        # Load Data
        df = pd.read_csv(dataset_path)
        
        # Strip whitespace from columns
        df.columns = df.columns.str.strip()
        
        # Map Labels to Integers
        risk_map = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
        
        # Clean up risk_level column (remove comments if any)
        df['risk_level'] = df['risk_level'].apply(lambda x: x.split('#')[0].strip())
        
        if not set(df['risk_level'].unique()).issubset(set(risk_map.keys())):
             self.stdout.write(self.style.ERROR(f"Invalid labels found: {df['risk_level'].unique()}"))
             return

        df['risk_target'] = df['risk_level'].map(risk_map)
        
        # Features
        features = ['cgpa', 'attendance_pct', 'fail_count', 'mid_avg', 'total_subjects']
        X = df[features]
        y = df['risk_target']

        # Train/Test Split
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

        self.stdout.write("Training Random Forest Classifier...")
        
        model = RandomForestClassifier(n_estimators=100, random_state=42)
        model.fit(X_train, y_train)

        # Evaluate
        score = model.score(X_test, y_test)
        self.stdout.write(self.style.SUCCESS(f"Model Accuracy: {score:.2f}"))
        
        # Save Model
        output_path = "student_risk_model.pkl"
        joblib.dump(model, output_path)
        
        self.stdout.write(self.style.SUCCESS(f"Risk model saved to {output_path}"))
