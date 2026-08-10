import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split, learning_curve
from sklearn.metrics import (
    precision_recall_curve, average_precision_score,
    confusion_matrix, ConfusionMatrixDisplay,
    classification_report
)
from sklearn.preprocessing import label_binarize
import os

# --- Configuration & Styling ---
os.makedirs('static/images', exist_ok=True)
plt.style.use('seaborn-v0_8-whitegrid')
DPI = 150

# Premium Color Palette
COLORS = {
    'Low Risk': '#1b80a1',    # Teal
    'Medium Risk': '#9a3572', # Magenta/Purple
    'High Risk': '#e68a00',   # Gold/Orange
    'Text': '#333333',
    'Grid': '#f0f0f0'
}

# 1. Load Dataset
data = pd.read_csv('datasets/student_data.csv')

def classify_risk(score):
    if score >= 75: return 'Low Risk'
    if score >= 50: return 'Medium Risk'
    return 'High Risk'

data['risk_label'] = data['final_score'].apply(classify_risk)
features = ['mid_avg', 'backlog_count', 'attendance', 'latest_result', 'prev_sgpa', 'cgpa']
X = data[features]
y = data['risk_label']
classes = ['Low Risk', 'Medium Risk', 'High Risk']

# Binarize output for Precision-Recall curves
y_bin = label_binarize(y, classes=classes)
X_train, X_test, y_train, y_test = train_test_split(X, y_bin, test_size=0.2, random_state=42)
X_train_labels, X_test_labels, y_train_labels, y_test_labels = train_test_split(X, y, test_size=0.2, random_state=42)

# Train Classifier
model = RandomForestClassifier(n_estimators=100, random_state=42)
model.fit(X_train, y_train)

# --- 1. Risk Distribution Bar Chart ---
print("Generating Risk Distribution...")
plt.figure(figsize=(10, 6), dpi=DPI)
dist = data['risk_label'].value_counts().reindex(classes)
sns.barplot(x=dist.index, y=dist.values, palette=[COLORS[c] for c in classes], hue=dist.index, legend=False)
plt.title('Student Dataset Distribution by Risk Level', fontsize=16, fontweight='bold', pad=20)
plt.ylabel('Number of Students', fontsize=12)
plt.xlabel('Risk Category', fontsize=12)
plt.grid(axis='y', linestyle='--', alpha=0.7)
plt.savefig('static/images/risk_distribution.png', bbox_inches='tight')
plt.close()

# --- 2. Feature Importance ---
print("Generating Feature Importance...")
# Re-train on full labels for importance
model_full = RandomForestClassifier(n_estimators=100, random_state=42)
model_full.fit(X, y)
importance = pd.Series(model_full.feature_importances_, index=features).sort_values(ascending=True)

plt.figure(figsize=(10, 6), dpi=DPI)
importance.plot(kind='barh', color='#1b80a1')
plt.title('Model Feature Importance Analysis', fontsize=16, fontweight='bold', pad=20)
plt.xlabel('Relative Importance Score', fontsize=12)
plt.grid(axis='x', linestyle='--', alpha=0.7)
plt.savefig('static/images/feature_importance.png', bbox_inches='tight')
plt.close()

# --- 3. Precision-Recall Curve ---
print("Generating Precision-Recall Curve...")
y_score = model.predict_proba(X_test)
# Fix for predict_proba returning list for multi-label
y_score_array = np.array([p[:, 1] for p in y_score]).T

plt.figure(figsize=(10, 8), dpi=DPI)
for i, class_name in enumerate(classes):
    precision, recall, _ = precision_recall_curve(y_test[:, i], y_score_array[:, i])
    avg_p = average_precision_score(y_test[:, i], y_score_array[:, i])
    plt.plot(recall, precision, lw=3, color=COLORS[class_name], label=f'{class_name} (AP = {avg_p:0.2f})')

plt.xlabel('Recall', fontsize=12, fontweight='600')
plt.ylabel('Precision', fontsize=12, fontweight='600')
plt.title('Precision-Recall Curve (Multi-Class)', fontsize=16, fontweight='800', pad=20)
plt.legend(loc="lower left", frameon=True, shadow=True)
plt.ylim([0.0, 1.05])
plt.xlim([0.0, 1.0])
plt.grid(True, linestyle='--', alpha=0.6)
plt.savefig('static/images/precision_recall_curve.png', bbox_inches='tight')
plt.close()

# --- 4. Confusion Matrix ---
print("Generating Confusion Matrix...")
# Train classifier on labels for CM
cm_model = RandomForestClassifier(n_estimators=100, random_state=42)
cm_model.fit(X_train_labels, y_train_labels)
y_pred = cm_model.predict(X_test_labels)
cm = confusion_matrix(y_test_labels, y_pred, labels=classes)

plt.figure(figsize=(10, 8), dpi=DPI)
sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', xticklabels=classes, yticklabels=classes, 
            annot_kws={"size": 14, "weight": "bold"}, cbar=False)
plt.title('Confusion Matrix: Predicted vs Actual Risk', fontsize=16, fontweight='bold', pad=20)
plt.ylabel('Actual Category', fontsize=12)
plt.xlabel('Predicted Category', fontsize=12)
plt.savefig('static/images/confusion_matrix.png', bbox_inches='tight')
plt.close()

# --- 5. Learning Curves ---
print("Generating Learning Curves...")
train_sizes, train_scores, test_scores = learning_curve(
    RandomForestClassifier(n_estimators=100, random_state=42), X, y, cv=5, 
    train_sizes=np.linspace(0.1, 1.0, 5), scoring='accuracy'
)

train_mean = np.mean(train_scores, axis=1)
train_std = np.std(train_scores, axis=1)
test_mean = np.mean(test_scores, axis=1)
test_std = np.std(test_scores, axis=1)

plt.figure(figsize=(10, 6), dpi=DPI)
plt.plot(train_sizes, train_mean, 'o-', color="#e68a00", label="Training Accuracy", lw=3)
plt.fill_between(train_sizes, train_mean - train_std, train_mean + train_std, alpha=0.1, color="#e68a00")
plt.plot(train_sizes, test_mean, 'o-', color="#1b80a1", label="Cross-validation Accuracy", lw=3)
plt.fill_between(train_sizes, test_mean - test_std, test_mean + test_std, alpha=0.1, color="#1b80a1")

plt.title('Model Learning Curves (Training vs Validation)', fontsize=16, fontweight='bold', pad=20)
plt.xlabel('Training Samples', fontsize=12)
plt.ylabel('Accuracy Score', fontsize=12)
plt.legend(loc="best", frameon=True, shadow=True)
plt.grid(True, linestyle='--', alpha=0.6)
plt.savefig('static/images/learning_curves.png', bbox_inches='tight')
plt.close()

# --- 6. Correlation Heatmap ---
print("Generating Correlation Heatmap...")
corr = data[features + ['final_score']].corr()
plt.figure(figsize=(10, 8), dpi=DPI)
sns.heatmap(corr, annot=True, cmap='coolwarm', fmt=".2f", linewidths=0.5)
plt.title('Feature Correlation Matrix', fontsize=16, fontweight='bold', pad=20)
plt.savefig('static/images/correlation_matrix.png', bbox_inches='tight')
plt.close()

print("All reports generated successfully in static/images/")
