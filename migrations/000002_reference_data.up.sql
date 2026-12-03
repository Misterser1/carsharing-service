-- =============================================================================
-- 000002_reference_data (up): справочники — классы автомобилей, опции, модели.
-- Без них нельзя добавить ни одного автомобиля: vehicles.model_id ссылается на модель.
-- =============================================================================

INSERT INTO vehicle_classes (code, name) VALUES
    ('ECONOMY',  'Эконом'),
    ('COMFORT',  'Комфорт'),
    ('BUSINESS', 'Бизнес'),
    ('SUV',      'Кроссовер / внедорожник');

INSERT INTO features (code, name) VALUES
    ('CHILD_SEAT',   'Детское кресло'),
    ('GPS',          'Навигатор'),
    ('WINTER_TIRES', 'Зимняя резина'),
    ('ROOF_RACK',    'Багажник на крыше'),
    ('PET_FRIENDLY', 'Разрешена перевозка животных');

INSERT INTO vehicle_models (class_id, brand, model, seats, transmission, fuel_type, tank_capacity_l)
SELECT c.id, m.brand, m.model, m.seats, m.transmission::transmission, m.fuel_type::fuel_type, m.tank
FROM (VALUES
    ('ECONOMY',  'Kia',     'Rio',      5, 'AUTOMATIC', 'PETROL',   50.0),
    ('ECONOMY',  'Hyundai', 'Solaris',  5, 'AUTOMATIC', 'PETROL',   50.0),
    ('COMFORT',  'Skoda',   'Octavia',  5, 'AUTOMATIC', 'PETROL',   50.0),
    ('COMFORT',  'Tesla',   'Model 3',  5, 'AUTOMATIC', 'ELECTRIC', NULL),
    ('BUSINESS', 'Toyota',  'Camry',    5, 'AUTOMATIC', 'PETROL',   60.0),
    ('SUV',      'Toyota',  'RAV4',     5, 'AUTOMATIC', 'HYBRID',   55.0)
) AS m (class_code, brand, model, seats, transmission, fuel_type, tank)
JOIN vehicle_classes c ON c.code = m.class_code;
