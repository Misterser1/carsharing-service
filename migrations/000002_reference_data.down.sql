-- =============================================================================
-- 000002_reference_data (down): удаление справочников в порядке, обратном вставке.
-- Если на модель уже ссылаются автомобили, сработает ON DELETE RESTRICT и откат
-- остановится: справочник, который используется, удалять нельзя.
-- =============================================================================

DELETE FROM vehicle_models
WHERE (brand, model) IN (
    ('Kia', 'Rio'), ('Hyundai', 'Solaris'), ('Skoda', 'Octavia'),
    ('Tesla', 'Model 3'), ('Toyota', 'Camry'), ('Toyota', 'RAV4')
);

DELETE FROM features
WHERE code IN ('CHILD_SEAT', 'GPS', 'WINTER_TIRES', 'ROOF_RACK', 'PET_FRIENDLY');

DELETE FROM vehicle_classes
WHERE code IN ('ECONOMY', 'COMFORT', 'BUSINESS', 'SUV');
