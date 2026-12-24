"""בדיקות לסיפורי המשתמש של אירועים (113–117)."""

import pytest


def _register(client, full_name, email):
    """רושמת משתמשת ומחזירה את כותרת ההרשאה שלה."""

    response = client.post(
        "/api/register",
        json={
            "full_name": full_name,
            "username": email.split("@")[0],
            "password": "Password123",
            "email": email,
            "salutation": "female"
        }
    )

    assert response.status_code == 201

    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def other_headers(client):
    """כותרת ההרשאה של משתמשת שנייה, שאינה המארגנת."""

    return _register(client, "יעל ברק", "yael@example.com")


def _create_event(client, headers, **overrides):
    """יוצרת אירוע בשם המשתמשת ומחזירה את התשובה."""

    body = {"name": "פיקניק בפארק", "description": "מביאים שמיכות ואוכל"}
    body.update(overrides)

    return client.post("/api/events", json=body, headers=headers)


# ---------------------------------------------------------------------------
# US 113 – יצירת אירוע עצמאי
# ---------------------------------------------------------------------------

def test_us113_ac1_registered_user_can_create_event(client, auth_headers):
    """קריטריון 1: משתמשת רשומה יכולה ליצור אירוע עצמאי."""

    response = _create_event(client, auth_headers)

    assert response.status_code == 201
    assert response.json()["name"] == "פיקניק בפארק"


def test_us113_ac1_requires_authentication(client):
    """דרישת אבטחה: אי אפשר ליצור אירוע בלי התחברות."""

    response = client.post(
        "/api/events",
        json={"name": "אירוע", "description": "תיאור"}
    )

    assert response.status_code == 401


def test_us113_ac2_ac4_event_saved_without_group(
    client, auth_headers, fake_database
):
    """קריטריונים 2 ו-4: האירוע נשמר במערכת ללא שיוך לקבוצה."""

    response = _create_event(client, auth_headers)

    stored = fake_database.tables["events"].rows

    assert len(stored) == 1
    assert stored[0]["id"] == response.json()["id"]
    assert "group_id" not in stored[0]


@pytest.mark.parametrize("field", ["name", "description"])
def test_us113_ac3_cannot_create_without_name_or_description(
    client, auth_headers, fake_database, field
):
    """קריטריון 3: חובה להזין שם ותיאור."""

    response = _create_event(client, auth_headers, **{field: ""})

    assert response.status_code == 422
    assert fake_database.tables.get("events") is None or (
        fake_database.tables["events"].rows == []
    )


def test_us113_ac3_whitespace_only_name_is_rejected(client, auth_headers):
    """קריטריון 3: שם שכולו רווחים נחשב שם חסר."""

    response = _create_event(client, auth_headers, name="   ")

    assert response.status_code == 422


def test_us113_ac3_name_and_description_are_trimmed(client, auth_headers):
    """קריטריון 3: רווחים מיותרים בקצוות אינם נשמרים."""

    response = _create_event(
        client, auth_headers, name="  ערב משחקים  ", description=" בבית שלי "
    )

    assert response.json()["name"] == "ערב משחקים"
    assert response.json()["description"] == "בבית שלי"


def test_us113_ac5_creator_is_organizer(
    client, auth_headers, registered_user
):
    """קריטריון 5: המשתמשת שיצרה את האירוע היא המארגנת שלו."""

    body = _create_event(client, auth_headers).json()

    assert body["organizer_id"] == registered_user["user"]["id"]
    assert body["is_organizer"] is True
    assert body["status"] == "active"


def test_us113_ac5_organizer_taken_from_token_not_body(
    client, auth_headers, registered_user
):
    """קריטריון 5: אי אפשר לקבוע מארגנת אחרת דרך גוף הבקשה."""

    body = _create_event(
        client, auth_headers, organizer_id="someone-else"
    ).json()

    assert body["organizer_id"] == registered_user["user"]["id"]


def test_us113_organizer_can_view_event(client, auth_headers):
    """המארגנת יכולה לפתוח את עמוד האירוע שיצרה."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.get(f"/api/events/{event_id}", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["description"] == "מביאים שמיכות ואוכל"


def test_us113_ac6_other_user_cannot_see_event(
    client, auth_headers, other_headers
):
    """קריטריון 6: משתמשת אחרת לא מקבלת גישה, ואף לא יודעת שהאירוע קיים."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.get(f"/api/events/{event_id}", headers=other_headers)

    assert response.status_code == 404


def test_us113_view_requires_authentication(client, auth_headers):
    """דרישת אבטחה: צפייה באירוע דורשת התחברות."""

    event_id = _create_event(client, auth_headers).json()["id"]

    assert client.get(f"/api/events/{event_id}").status_code == 401


@pytest.mark.parametrize("event_id", ["not-a-uuid", "00000000-0000-0000-0000-000000000000"])
def test_us113_missing_event_returns_404(client, auth_headers, event_id):
    """אירוע שלא קיים, או מזהה לא תקין, מחזירים 404."""

    response = client.get(f"/api/events/{event_id}", headers=auth_headers)

    assert response.status_code == 404


def test_us113_my_events_lists_only_events_i_organize(
    client, auth_headers, other_headers, fake_database
):
    """רשימת "האירועים שלי" כוללת רק אירועים שאני מארגנת, מהחדש לישן."""

    _create_event(client, auth_headers, name="ראשון")
    _create_event(client, auth_headers, name="שני")
    _create_event(client, other_headers, name="של יעל")

    # זמני יצירה קבועים, כדי שהסדר לא יהיה תלוי ברזולוציית השעון
    for index, row in enumerate(fake_database.tables["events"].rows):
        row["created_at"] = f"2026-01-0{index + 1}T00:00:00+00:00"

    response = client.get("/api/me/events", headers=auth_headers)

    assert response.status_code == 200
    assert [event["name"] for event in response.json()] == ["שני", "ראשון"]


def test_us113_my_events_empty(client, auth_headers):
    """מקרה קצה: משתמשת בלי אירועים מקבלת רשימה ריקה."""

    response = client.get("/api/me/events", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == []


def test_us113_my_events_requires_authentication(client):
    """דרישת אבטחה: הרשימה דורשת התחברות."""

    assert client.get("/api/me/events").status_code == 401


def test_us113_create_event_without_returned_row_raises(monkeypatch):
    """מקרה קצה: ה-DB לא החזיר את השורה שנשמרה. עדיף שגיאה ברורה מאירוע בלי id."""

    import database
    import event_repository
    from errors import DatabaseError

    class EmptyResponse:
        data = []

    class EmptyClient:
        def table(self, _name):
            return self

        def insert(self, _row):
            return self

        def execute(self):
            return EmptyResponse()

    monkeypatch.setattr(database, "get_client", lambda: EmptyClient())

    with pytest.raises(DatabaseError):
        event_repository.create_event(
            name="פיקניק", description="", organizer_id="1"
        )


# ---------------------------------------------------------------------------
# US 114 – אירוע שקשור לקבוצה אחת או יותר
# ---------------------------------------------------------------------------

def _create_group(client, headers, name="חברות מהתואר"):
    """יוצרת קבוצה דרך ה-endpoint של US 97, ומחזירה את המזהה שלה."""

    response = client.post(
        "/api/groups",
        json={"name": name, "icon": "👥", "color": "#4f46e5"},
        headers=headers
    )

    assert response.status_code == 201

    return response.json()["id"]


def _user_id(client, headers):
    """מחזירה את מזהה המשתמשת לפי הטוקן שלה."""

    return client.get("/api/users/me", headers=headers).json()["id"]


def _join_group(fake_database, group_id, user_id, role="member"):
    """מצרפת משתמשת לקבוצה ישירות בבסיס הנתונים המזויף.

    עדיין אין endpoint להצטרפות (Epic 83), לכן הבדיקות מוסיפות חברות כך.
    """

    fake_database.table("group_members").insert(
        {"group_id": group_id, "user_id": user_id, "role": role}
    ).execute()


def test_us114_ac1_member_can_create_event_in_group(client, auth_headers):
    """קריטריון 1: אפשר ליצור אירוע במסגרת קבוצה שאני חברה בה."""

    group_id = _create_group(client, auth_headers)

    response = _create_event(client, auth_headers, group_ids=[group_id])

    assert response.status_code == 201
    assert [group["id"] for group in response.json()["groups"]] == [group_id]


def test_us114_ac2_event_linked_to_multiple_groups(client, auth_headers):
    """קריטריון 2: אפשר לשייך את האירוע לכמה קבוצות במקביל."""

    first = _create_group(client, auth_headers, "א - משפחה")
    second = _create_group(client, auth_headers, "ב - עבודה")

    response = _create_event(client, auth_headers, group_ids=[first, second])

    assert response.status_code == 201
    assert {group["id"] for group in response.json()["groups"]} == {first, second}


def test_us114_ac2_duplicate_group_is_linked_once(
    client, auth_headers, fake_database
):
    """מקרה קצה: אותה קבוצה פעמיים נשמרת פעם אחת."""

    group_id = _create_group(client, auth_headers)

    _create_event(client, auth_headers, group_ids=[group_id, group_id])

    assert len(fake_database.tables["event_groups"].rows) == 1


def test_us114_ac3_regular_member_can_create_event(
    client, auth_headers, other_headers, fake_database
):
    """קריטריון 3: חברה רגילה (לא מנהלת) יכולה ליצור אירוע בקבוצה."""

    group_id = _create_group(client, auth_headers)
    _join_group(fake_database, group_id, _user_id(client, other_headers))

    response = _create_event(client, other_headers, group_ids=[group_id])

    assert response.status_code == 201
    assert response.json()["is_organizer"] is True


def test_us114_cannot_use_group_i_am_not_member_of(
    client, auth_headers, other_headers, fake_database
):
    """רק קבוצות שאני חברה בהן. אחרת 403, והאירוע לא נוצר."""

    group_id = _create_group(client, auth_headers)

    response = _create_event(client, other_headers, group_ids=[group_id])

    assert response.status_code == 403
    assert fake_database.tables.get("events") is None or (
        fake_database.tables["events"].rows == []
    )


def test_us114_unknown_group_is_rejected(client, auth_headers):
    """מקרה קצה: קבוצה שלא קיימת נדחית."""

    response = _create_event(
        client, auth_headers, group_ids=["00000000-0000-0000-0000-000000000000"]
    )

    assert response.status_code == 403


def test_us114_ac4_group_link_is_saved(client, auth_headers):
    """קריטריון 4: השיוך נשמר ומוצג גם כשפותחים את האירוע מחדש."""

    group_id = _create_group(client, auth_headers, "שכנות")
    event_id = _create_event(
        client, auth_headers, group_ids=[group_id]
    ).json()["id"]

    response = client.get(f"/api/events/{event_id}", headers=auth_headers)

    assert response.json()["groups"] == [{"id": group_id, "name": "שכנות"}]


def test_us114_ac5_creator_is_organizer(client, auth_headers):
    """קריטריון 5: היוצרת היא המארגנת גם באירוע קבוצתי."""

    group_id = _create_group(client, auth_headers)

    body = _create_event(client, auth_headers, group_ids=[group_id]).json()

    assert body["organizer_id"] == _user_id(client, auth_headers)


def test_us114_ac6_group_membership_does_not_grant_access(
    client, auth_headers, other_headers, fake_database
):
    """קריטריון 6: חברה בקבוצה לא מקבלת גישה לאירוע באופן אוטומטי."""

    group_id = _create_group(client, auth_headers)
    _join_group(fake_database, group_id, _user_id(client, other_headers))
    event_id = _create_event(
        client, auth_headers, group_ids=[group_id]
    ).json()["id"]

    response = client.get(f"/api/events/{event_id}", headers=other_headers)

    assert response.status_code == 404


def test_us114_standalone_event_has_no_groups(client, auth_headers):
    """אירוע בלי קבוצות נשאר אירוע עצמאי (US 113)."""

    assert _create_event(client, auth_headers).json()["groups"] == []


# ---------------------------------------------------------------------------
# US 114 – אירוע לא נשאר חצי-שמור כשהשיוך לקבוצות נכשל
# ---------------------------------------------------------------------------

def test_us114_ac4_failed_group_link_removes_event(
    client, auth_headers, fake_database, monkeypatch
):
    """קריטריון 4: אם שמירת השיוך נכשלה, האירוע לא נשאר כאירוע עצמאי."""

    import event_repository
    from errors import DatabaseError

    group_id = _create_group(client, auth_headers)

    def failing_link(event_id, group_ids):
        raise DatabaseError("link_groups failed")

    monkeypatch.setattr(event_repository, "link_groups", failing_link)

    response = _create_event(client, auth_headers, group_ids=[group_id])

    assert response.status_code == 500
    assert fake_database.tables["events"].rows == []


# ---------------------------------------------------------------------------
# US 115 – עריכת פרטי אירוע
# ---------------------------------------------------------------------------

def _cancel_directly(fake_database, event_id):
    """מסמנת אירוע כמבוטל ישירות ב-DB המזויף (הביטול עצמו הוא US 116)."""

    for row in fake_database.tables["events"].rows:
        if row["id"] == event_id:
            row["status"] = "cancelled"


def test_us115_ac1_ac3_ac4_organizer_can_edit(client, auth_headers):
    """קריטריונים 1, 3 ו-4: המארגנת משנה שם ותיאור והשינוי נשמר."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.patch(
        f"/api/events/{event_id}",
        json={"name": "פיקניק בים", "description": "נפגשות בחוף"},
        headers=auth_headers
    )

    assert response.status_code == 200
    assert response.json()["name"] == "פיקניק בים"
    assert response.json()["updated_at"] is not None


def test_us115_ac5_updated_details_are_shown(client, auth_headers):
    """קריטריון 5: אחרי השמירה רואים את הפרטים המעודכנים."""

    event_id = _create_event(client, auth_headers).json()["id"]

    client.patch(
        f"/api/events/{event_id}",
        json={"description": "תיאור חדש"},
        headers=auth_headers
    )

    body = client.get(f"/api/events/{event_id}", headers=auth_headers).json()

    assert body["description"] == "תיאור חדש"
    assert body["name"] == "פיקניק בפארק"


def test_us115_ac1_other_user_cannot_edit(
    client, auth_headers, other_headers
):
    """קריטריון 1: משתמשת שאינה המארגנת מקבלת 403, והאירוע לא משתנה."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.patch(
        f"/api/events/{event_id}", json={"name": "נפרץ"}, headers=other_headers
    )

    assert response.status_code == 403

    body = client.get(f"/api/events/{event_id}", headers=auth_headers).json()

    assert body["name"] == "פיקניק בפארק"


def test_us115_ac7_group_admin_cannot_edit(
    client, auth_headers, other_headers, fake_database
):
    """קריטריון 7 (וגם US 114 קריטריון 7): מנהלת הקבוצה לא יכולה לערוך."""

    group_id = _create_group(client, other_headers)
    _join_group(fake_database, group_id, _user_id(client, auth_headers))
    event_id = _create_event(
        client, auth_headers, group_ids=[group_id]
    ).json()["id"]

    response = client.patch(
        f"/api/events/{event_id}", json={"name": "x"}, headers=other_headers
    )

    assert response.status_code == 403


def test_us115_ac6_can_edit_active_event_after_its_date(
    client, auth_headers, fake_database
):
    """קריטריון 6: אירוע פעיל ניתן לעריכה גם אחרי שהתאריך שלו עבר."""

    event_id = _create_event(client, auth_headers).json()["id"]
    fake_database.tables["events"].rows[0]["scheduled_at"] = (
        "2020-01-01T18:00:00+00:00"
    )

    response = client.patch(
        f"/api/events/{event_id}", json={"name": "סיכום"}, headers=auth_headers
    )

    assert response.status_code == 200
    assert response.json()["name"] == "סיכום"


def test_us115_ac8_cannot_edit_cancelled_event(
    client, auth_headers, fake_database
):
    """קריטריון 8: אי אפשר לערוך אירוע שבוטל."""

    event_id = _create_event(client, auth_headers).json()["id"]
    _cancel_directly(fake_database, event_id)

    response = client.patch(
        f"/api/events/{event_id}", json={"name": "x"}, headers=auth_headers
    )

    assert response.status_code == 409


def test_us115_ac3_cannot_save_empty_name(client, auth_headers):
    """קריטריון 3: גם בעריכה, השם לא יכול להיות ריק."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.patch(
        f"/api/events/{event_id}", json={"name": "  "}, headers=auth_headers
    )

    assert response.status_code == 422


def test_us115_empty_update_is_rejected(client, auth_headers):
    """מקרה קצה: בקשה בלי שדות לעדכון נדחית."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.patch(
        f"/api/events/{event_id}", json={}, headers=auth_headers
    )

    assert response.status_code == 422


def test_us115_organizer_cannot_be_changed(
    client, auth_headers, registered_user
):
    """אבטחה: אי אפשר להחליף מארגנת דרך גוף הבקשה."""

    event_id = _create_event(client, auth_headers).json()["id"]

    body = client.patch(
        f"/api/events/{event_id}",
        json={"name": "חדש", "organizer_id": "someone-else"},
        headers=auth_headers
    ).json()

    assert body["organizer_id"] == registered_user["user"]["id"]


def test_us115_edit_requires_authentication(client, auth_headers):
    """דרישת אבטחה: עריכה דורשת התחברות."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.patch(f"/api/events/{event_id}", json={"name": "x"})

    assert response.status_code == 401


def test_us115_edit_missing_event_returns_404(client, auth_headers):
    """מקרה קצה: עריכת אירוע שלא קיים מחזירה 404."""

    response = client.patch(
        "/api/events/00000000-0000-0000-0000-000000000000",
        json={"name": "x"},
        headers=auth_headers
    )

    assert response.status_code == 404

# ---------------------------------------------------------------------------
# US 178 – בחירת סוג תיאום מועד באירוע (T42)
# ---------------------------------------------------------------------------

def test_us178_create_event_defaults_to_fixed_date_mode(client, auth_headers):
    """ברירת המחדל ביצירת אירוע היא תאריך קבוע (fixed)."""

    response = _create_event(
        client,
        auth_headers,
        fixed_datetime="2027-01-10T18:00:00+00:00"
    )

    assert response.status_code == 201
    body = response.json()
    assert body["date_mode"] == "fixed"
    assert body["fixed_datetime"] == "2027-01-10T18:00:00+00:00"


def test_us178_rejects_invalid_date_mode(client, auth_headers):
    """ערך date_mode שאינו fixed/poll נדחה ב-422."""

    response = _create_event(client, auth_headers, date_mode="invalid")

    assert response.status_code == 422


def test_us178_switch_to_poll_preserves_fixed_datetime_if_not_cleared(
    client, auth_headers
):
    """מעבר מ-fixed ל-poll לא מוחק fixed_datetime אם לא נשלח איפוס מפורש."""

    event_id = _create_event(
        client,
        auth_headers,
        date_mode="fixed",
        fixed_datetime="2027-01-10T18:00:00+00:00"
    ).json()["id"]

    response = client.patch(
        f"/api/events/{event_id}",
        headers=auth_headers,
        json={
            "date_mode": "poll",
            "poll_deadline": "2027-01-05T12:00:00+00:00",
            "date_options": [
                "2027-01-10T18:00:00+00:00",
                "2027-01-12T18:00:00+00:00",
            ],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["date_mode"] == "poll"
    assert body["fixed_datetime"] == "2027-01-10T18:00:00+00:00"


def test_us178_non_organizer_cannot_change_date_mode(
    client, auth_headers, other_headers
):
    """משתמשת שאינה המארגנת מקבלת 403 בעדכון date_mode."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.patch(
        f"/api/events/{event_id}",
        headers=other_headers,
        json={"date_mode": "poll"},
    )

    assert response.status_code == 403


def test_us178_requires_authentication(client, auth_headers):
    """שינוי date_mode דורש התחברות (401)."""

    event_id = _create_event(client, auth_headers).json()["id"]

    response = client.patch(
        f"/api/events/{event_id}",
        json={"date_mode": "poll"},
    )

    assert response.status_code == 401