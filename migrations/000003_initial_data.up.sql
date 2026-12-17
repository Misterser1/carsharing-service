-- =============================================================================
-- 000003_initial_data (up): стартовые парковки и тарифы.
-- Без них после запуска с чистого листа (docker compose down -v && up) нельзя
-- поставить автомобиль на парковку и забронировать его — API для них пока нет.
-- =============================================================================

INSERT INTO locations (name, address, latitude, longitude, capacity) VALUES
    ('Парковка «Тверская»',     'Москва, ул. Тверская, 7',          55.757600, 37.613100, 20),
    ('Парковка «Белорусская»',  'Москва, пл. Тверская Застава, 7',  55.776700, 37.581700, 30),
    ('Парковка «Сокольники»',   'Москва, ул. Сокольнический Вал, 1', 55.789300, 37.679800, 15);

INSERT INTO tariffs (class_id, name, price_per_minute, price_per_km, price_per_day, deposit_amount)
SELECT c.id, t.name, t.per_minute, t.per_km, t.per_day, t.deposit
FROM (VALUES
    ('ECONOMY',  'Эконом',   9.90, 12.00, 2990.00,  5000.00),
    ('COMFORT',  'Комфорт', 14.90, 16.00, 4490.00, 10000.00),
    ('BUSINESS', 'Бизнес',  24.90, 25.00, 7990.00, 20000.00),
    ('SUV',      'Кроссовер', 19.90, 20.00, 5990.00, 15000.00)
) AS t (class_code, name, per_minute, per_km, per_day, deposit)
JOIN vehicle_classes c ON c.code = t.class_code;
