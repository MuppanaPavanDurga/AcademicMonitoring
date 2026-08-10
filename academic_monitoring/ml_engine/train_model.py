import pandas as pd
import pickle
from sklearn.ensemble import RandomForestRegressor

# Load dataset
data = pd.read_csv('datasets/student_data.csv')

# Features and target
# Priority: mid_avg, backlog_count, attendance, latest_result, prev_sgpa, cgpa
X = data[['mid_avg', 'backlog_count', 'attendance', 'latest_result', 'prev_sgpa', 'cgpa']]
y = data['final_score']

# Train model
model = RandomForestRegressor(n_estimators=100, random_state=42)
model.fit(X, y)

# Save model
with open('ml_engine/student_model.pkl', 'wb') as f:
    pickle.dump(model, f)

print("ML Model trained with refined features successfully!")
