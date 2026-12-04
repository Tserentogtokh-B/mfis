-- Run with psql against the same PostGIS database that serves the dashboard.
-- Reference reports, location sources and interpretation are in docs/major_fires.md.
-- Times are local to the incident. End is exclusive. No satellite coordinates
-- were used to choose the search areas. For cases with only a distance/bearing,
-- require the reported soum, +/-22.5 degrees and +/-25% distance (at least 5 km).
WITH cases(id, unit_code, start_at, end_at, lon, lat, bearing, km) AS (
    VALUES
      ('khashlig', '93677404B78504825673469', timestamp '2019-04-22', timestamp '2019-05-14', 110.18333, 48.68333, 45, 80),
      ('tsaidam', '93677404B3085807680593', '2024-04-20 09:28', '2024-04-21 03:30', NULL, NULL, NULL, NULL),
      ('khoyor_davaa', '93677404B25826466624869', '2025-04-28 11:41', '2025-05-02 06:35', 105.880556, 50.0675, 225, 40),
      ('bogdkhan', NULL, '2025-04-28 17:56', '2025-04-29 10:30', 106.9007137, 47.8321168, NULL, 5),
      ('tergiin', '93677404B44653121732783', '2025-06-19 19:10', '2025-06-24 09:25', 106.74076, 48.37062, 45, 70),
      ('dorgon', '93677404B4874653776406', '2025-06-22 11:32', '2025-06-25', 106.49861, 50.31556, 180, 30),
      ('jolog', '93677404B26765322238100', '2025-06-24 14:00', '2025-06-27 12:00', 99.23333, 50.68333, 0, 120),
      ('baruun_tas', '93677404B78504825673469', '2025-06-26 13:37', '2025-06-29 09:15', 110.18333, 48.68333, 315, 120)
), spread(id, adjacent_code) AS (
    -- NEMA confirms the Zuunburen fire spread to Khushaat (post/165795).
    VALUES ('khoyor_davaa','93677404B66218634749011')
), windows AS (
    SELECT c.*, CASE WHEN x.adjacent_code IS NULL THEN u.geom
                     ELSE ST_Union(u.geom, adjacent.geom) END AS soum,
           ST_Point(lon,lat,4326)::geography AS origin,
           start_at AT TIME ZONE 'Asia/Ulaanbaatar' AS t0,
           end_at AT TIME ZONE 'Asia/Ulaanbaatar' AS t1
    FROM cases c LEFT JOIN admin_unit u ON u.code = c.unit_code
    LEFT JOIN spread x ON x.id = c.id LEFT JOIN admin_unit adjacent ON adjacent.code=x.adjacent_code
), search_areas AS (
    -- Intersect the soum with the reported compass sector. A road distance can
    -- put a nominal sector outside the soum entirely, making a zero inconclusive.
    SELECT w.*, a.sector,
           CASE WHEN w.bearing IS NOT NULL THEN
             round((ST_Area(ST_Intersection(w.soum, a.sector)::geography)/1e6)::numeric,1)
           END AS sector_in_soum_km2
    FROM windows w LEFT JOIN LATERAL (
        SELECT ST_MakePolygon(ST_AddPoint(line, ST_StartPoint(line))) AS sector
        FROM (
            SELECT ST_MakeLine(ST_Project(w.origin,
                       1000*(w.km + side*greatest(5,0.25*w.km)),
                       radians(w.bearing + step*0.5))::geometry ORDER BY side, side*step) AS line
            FROM generate_series(-45,45) step CROSS JOIN (VALUES (-1),(1)) AS sides(side)
            WHERE w.bearing IS NOT NULL
        ) p
    ) a ON true
), observations AS NOT MATERIALIZED (
    SELECT source, acq_datetime, geom, in_forest, alert_class, confidence,
           false AS raw, NULL::int AS raw_type, false AS missing
    FROM fire_event
\if :{?raw_audit}
    UNION ALL
    SELECT r.source, r.acq_datetime, r.geom, NULL, NULL, NULL,
           true, r.raw_type, f.id IS NULL
    FROM audit_raw r LEFT JOIN fire_event f USING (source, acq_datetime, geom)
\endif
), regional AS (
    SELECT w.id, f.acq_datetime, f.source, f.in_forest, f.alert_class, f.confidence,
           f.raw, f.raw_type, f.missing,
           f.acq_datetime >= w.t0 AS during,
           ST_Distance(w.origin,f.geom::geography)/1000 AS distance_km,
           degrees(ST_Azimuth(w.origin,f.geom::geography)) AS angle,
           w.bearing, w.km, w.unit_code IS NULL OR ST_Covers(w.soum,f.geom) AS in_soum
    FROM search_areas w JOIN observations f
      ON f.acq_datetime >= w.t0 - (w.t1-w.t0) AND f.acq_datetime < w.t1
     AND (ST_Covers(w.soum, f.geom)
          OR (w.unit_code IS NULL AND ST_DWithin(w.origin,f.geom::geography,2*w.km*1000))
          OR (w.sector IS NOT NULL AND f.geom && ST_Expand(w.sector, 0.01)))
), sectors AS (
    SELECT *, (km IS NULL OR (bearing IS NULL AND distance_km <= km)
       OR (bearing IS NOT NULL AND abs(distance_km - km) <= greatest(5,0.25*km)
           AND cos(radians(angle - bearing)) >= cos(radians(22.5)))) AS in_sector
    FROM regional
), screened AS (
    SELECT *, in_sector AND in_soum AS inside FROM sectors
)
SELECT w.id, (w.unit_code IS NULL OR w.soum IS NOT NULL) AS boundary_ok,
       w.sector_in_soum_km2,
       count(*) FILTER (WHERE during AND inside AND NOT raw) AS detections,
       count(*) FILTER (WHERE during AND inside AND in_forest) AS forest,
       count(*) FILTER (WHERE during AND inside AND in_forest AND confidence IN ('n','h')) AS forest_nh,
       count(*) FILTER (WHERE during AND inside AND alert_class='near_forest') AS near_forest,
       count(*) FILTER (WHERE during AND inside AND alert_class='non_forest') AS non_forest,
       count(*) FILTER (WHERE during AND inside AND alert_class='static') AS static,
       count(*) FILTER (WHERE NOT during AND inside AND alert_class <> 'static') AS prior_nonstatic,
       count(*) FILTER (WHERE during AND in_soum AND NOT raw) AS wider_total,
       count(*) FILTER (WHERE during AND in_soum AND in_forest) AS wider_forest,
       count(*) FILTER (WHERE during AND in_sector AND NOT in_soum AND NOT raw) AS sector_outside_soum,
\if :{?raw_audit}
       count(*) FILTER (WHERE during AND inside AND raw) AS raw_all_types,
       count(*) FILTER (WHERE during AND inside AND raw AND raw_type <> 0) AS raw_nonveg,
       count(*) FILTER (WHERE during AND inside AND raw AND raw_type=0 AND missing) AS raw_veg_missing,
\endif
       min(acq_datetime) FILTER (WHERE during AND inside AND alert_class <> 'static')
           AT TIME ZONE 'Asia/Ulaanbaatar' AS first_nonstatic_local,
       array_agg(DISTINCT source ORDER BY source) FILTER (WHERE during AND inside AND NOT raw) AS sensors
FROM search_areas w LEFT JOIN screened s ON s.id = w.id
GROUP BY w.id,w.unit_code,w.soum IS NOT NULL,w.sector_in_soum_km2,w.t0 ORDER BY w.t0;
