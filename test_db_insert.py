import cv2
from analytics_store import TrafficStore

def test_insert():
    store = TrafficStore()
    frame = cv2.imread("cctv_garbage_test.jpg")
    _, buffer = cv2.imencode('.jpg', frame)
    jpg_bytes = buffer.tobytes()
    
    store.record_garbage_event(
        session_id="test_session",
        model_label="plastic_bottle",
        confidence=0.99,
        evidence_image=jpg_bytes,
        camera={"camera_key": "192.168.0.241_ch1"}
    )
    
    store.record_garbage_event(
        session_id="test_session",
        model_label="general_litter",
        confidence=0.85,
        evidence_image=jpg_bytes,
        camera={"camera_key": "192.168.0.241_ch1"}
    )
    print("Inserted garbage events successfully.")

if __name__ == "__main__":
    test_insert()
