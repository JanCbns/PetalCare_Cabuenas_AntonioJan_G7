# PetalCare – Entity Relationship Diagram (PD2)

```mermaid
erDiagram
    CUSTOMUSER ||--o{ PLANT : owns
    CUSTOMUSER ||--o{ CARESCHEDULE : "created by"
    CUSTOMUSER ||--o{ CARETASK : "belongs to"
    PLANT ||--o{ CARESCHEDULE : has
    CARETYPE ||--o{ CARESCHEDULE : classifies
    CARESCHEDULE ||--o{ CARETASK : generates

    CUSTOMUSER { bigint id PK
        string username UK
        string email UK
        string role "PLANT_OWNER | ADMIN"
        string contact_number
        string profile_photo }
    PLANT { bigint id PK
        bigint owner_id FK
        string name "unique per owner (case-insens.)"
        string species
        string location
        date date_acquired
        text notes
        timestamptz created_at
        timestamptz updated_at }
    CARETYPE { bigint id PK
        string name UK
        string description
        bool is_active }
    CARESCHEDULE { bigint id PK
        bigint plant_id FK
        bigint care_type_id FK
        bigint user_id FK
        timestamptz start_datetime
        smallint repeat_interval_days "NULL or 1-365"
        timestamptz created_at }
    CARETASK { bigint id PK
        bigint schedule_id FK
        bigint user_id FK
        timestamptz due_datetime
        string status "PENDING | DONE | SKIPPED"
        timestamptz completed_at
        timestamptz created_at }
```

## Constraints
- `plants_plant`: UNIQUE (LOWER(name), owner_id); owner → `accounts_customuser` ON DELETE CASCADE
- `care_careschedule`: UNIQUE (plant_id, care_type_id); CHECK repeat_interval_days IS NULL OR BETWEEN 1 AND 365; care_type → `care_caretype` ON DELETE PROTECT
- `care_caretask`: partial UNIQUE (schedule_id) WHERE status = 'PENDING'; index (user_id, status, due_datetime)
- `care_caretype` is seeded with Watering, Fertilizing and Repotting by migration `care/0002_seed_care_types`.

## New tables
`plants_plant`, `care_caretype`, `care_careschedule`, `care_caretask` (in addition to the PD1 tables).
