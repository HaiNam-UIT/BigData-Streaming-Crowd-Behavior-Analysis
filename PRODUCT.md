# Plaza monitor

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Working assumption from the project demo and the current request. The primary user is someone monitoring or demonstrating crowd activity using synchronized plaza cameras.

## Product purpose

Show two camera views and the estimated people on their shared ground plane. Help viewers inspect camera synchronization, compare detections, and see where Flink merged two views of the same person.

## Operating context

The current demo replays WILDTRACK footage for CAM01 and CAM03. The edge producer invokes YOLO through FastAPI, Kafka carries frame records, and PyFlink pairs frames and assigns map IDs. React receives the resulting views over a WebSocket.

## Capabilities and constraints

- Stream paired camera frames, including missing views and connection status.
- Lead with the two feeds side by side and place the unified map below.
- Plot meter coordinates and distinguish one-camera observations from cross-camera matches.
- Keep counts labeled as estimates. Map IDs are short-lived track IDs.
- Use the supplied footage and calibration. The live feed can pause or finish.
