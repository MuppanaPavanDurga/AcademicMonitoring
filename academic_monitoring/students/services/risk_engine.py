def calculate_academic_risk(mid_avg, backlog_count, attendance, latest_result, prev_sgpa, cgpa):
    """
    Weighted Priority Fallback:
    1. Mid Marks (30%)
    2. Backlog Count (25%)
    3. Attendance (20%)
    4. Latest Result (10%)
    5. Previous SGPA (10%)
    6. CGPA (5%)
    """
    risk_score = 0.0

    # 1. Mid Marks (30%)
    if mid_avg < 40:
        risk_score += 0.3
    elif mid_avg < 60:
        risk_score += 0.15

    # 2. Backlog Count (25%)
    if backlog_count >= 3:
        risk_score += 0.25
    elif backlog_count >= 1:
        risk_score += 0.15

    # 3. Attendance (20%)
    if attendance < 65:
        risk_score += 0.2
    elif attendance < 75:
        risk_score += 0.1

    # 4. Latest Result (10%)
    if latest_result == 0:
        risk_score += 0.1

    # 5. Previous SGPA (10%)
    if prev_sgpa < 5.0:
        risk_score += 0.1
    elif prev_sgpa < 6.5:
        risk_score += 0.05

    # 6. CGPA (5%)
    if cgpa < 5.0:
        risk_score += 0.05
    elif cgpa < 6.5:
        risk_score += 0.02

    risk_score = min(risk_score, 1.0)

    # 🔹 High-Performer Safety Override
    if attendance > 85.0 and mid_avg > 80.0:
        if risk_score >= 0.7:
             # If attendance/marks are excellent, cap risk at MEDIUM even with other negatives
             risk_score = 0.45

    if risk_score >= 0.7:
        return "HIGH", round(risk_score, 2)
    elif risk_score >= 0.4:
        return "MEDIUM", round(risk_score, 2)
    else:
        return "LOW", round(risk_score, 2)
