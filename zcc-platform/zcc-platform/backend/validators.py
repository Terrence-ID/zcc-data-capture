"""
Input validation — South African ID checksum, phone, email, etc.
"""
import re


def validate_sa_id(id_number):
    """
    Validate a South African ID number.
    Uses the Luhn algorithm for the checksum digit.
    Returns (is_valid, error_message).
    """
    if not id_number:
        return False, 'ID number is required'

    id_number = id_number.strip()

    if not id_number.isdigit():
        return False, 'ID number must contain only digits'

    if len(id_number) != 13:
        return False, 'ID number must be exactly 13 digits'

    # Luhn checksum validation
    try:
        total = 0
        for i, digit in enumerate(id_number):
            d = int(digit)
            if i % 2 == 0:
                total += d
            else:
                doubled = d * 2
                total += doubled if doubled < 10 else doubled - 9
        if total % 10 != 0:
            return False, 'Invalid ID number (checksum failed)'
    except ValueError:
        return False, 'Invalid ID number format'

    # Basic date sanity check (first 6 digits are YYMMDD)
    month = int(id_number[2:4])
    day = int(id_number[4:6])
    if month < 1 or month > 12:
        return False, 'Invalid ID number (bad month)'
    if day < 1 or day > 31:
        return False, 'Invalid ID number (bad day)'

    return True, None


def validate_phone(phone):
    """Validate SA phone number (accepts 0XX XXX XXXX or +27XX... formats)."""
    if not phone:
        return False, 'Phone number is required'

    # Strip spaces, hyphens, parentheses
    cleaned = re.sub(r'[\s\-\(\)]', '', phone)

    # Accept +27 format or 0 format
    if cleaned.startswith('+27'):
        cleaned = '0' + cleaned[3:]
    elif cleaned.startswith('27') and len(cleaned) == 11:
        cleaned = '0' + cleaned[2:]

    if not re.match(r'^0\d{9}$', cleaned):
        return False, 'Phone must be a valid SA number (10 digits starting with 0)'

    return True, cleaned


def validate_email(email):
    """Email is optional but if provided must be valid-ish."""
    if not email:
        return True, None
    email = email.strip()
    if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        return False, 'Invalid email address'
    return True, email


def sanitize_text(text, max_len=200):
    """Strip control chars and limit length."""
    if not text:
        return ''
    text = str(text).strip()
    text = re.sub(r'[\x00-\x1f\x7f]', '', text)  # remove control chars
    return text[:max_len]


# Allowed values for enum-like fields
VALID_REGIONS = {
    'Gauteng', 'Limpopo', 'Mpumalanga', 'North West', 'KwaZulu-Natal',
    'Western Cape', 'Eastern Cape', 'Northern Cape', 'Free State',
    'International'
}

VALID_ROLES = {
    'General Member', 'Choir Member', 'Band Member', 'Youth Member',
    "Women's League", "Men's League", 'Deacon / Deaconess',
    'Bishop / Overseer', 'Visiting Delegation'
}


def validate_registration(data):
    """
    Validate a registration payload.
    Returns (is_valid, errors_dict_or_cleaned_data).
    """
    errors = {}
    cleaned = {}

    # Required text fields
    for field, label, max_len in [
        ('first_name', 'First name', 60),
        ('last_name', 'Surname', 60),
        ('congregation', 'Congregation', 120),
        ('attendance', 'Attendance', 100),
    ]:
        val = sanitize_text(data.get(field, ''), max_len)
        if not val:
            errors[field] = f'{label} is required'
        else:
            cleaned[field] = val

    # ID number
    valid, err = validate_sa_id(data.get('id_number', ''))
    if not valid:
        errors['id_number'] = err
    else:
        cleaned['id_number'] = data['id_number'].strip()

    # Phone
    valid, result = validate_phone(data.get('phone', ''))
    if not valid:
        errors['phone'] = result
    else:
        cleaned['phone'] = result

    # Email (optional)
    valid, result = validate_email(data.get('email', ''))
    if not valid:
        errors['email'] = result
    else:
        cleaned['email'] = result or ''

    # Enum fields
    region = sanitize_text(data.get('region', ''), 50)
    if region not in VALID_REGIONS:
        errors['region'] = 'Please select a valid province'
    else:
        cleaned['region'] = region

    role = sanitize_text(data.get('role', ''), 50)
    if role not in VALID_ROLES:
        errors['role'] = 'Please select a valid role'
    else:
        cleaned['role'] = role

    if errors:
        return False, errors
    return True, cleaned
