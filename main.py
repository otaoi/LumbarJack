import cv2
import mediapipe as mp
import time
from plyer import notification
import pyautogui

# mp_pose = mp.solution.pose
# mp_drawing = mp.solutions.drawing_utils

def findPosition(self, img, draw=False):
    """
    Finds the positions of pose landmarks in the given image and optionally draws circles around them.

    Parameters:
    - img: The input image.
    - draw: If True, draw circles around the pose landmarks.

    Returns:
    - lmList: A list containing landmark positions [id, x, y].
    """
    lmList = []
    for id, lm in enumerate(self.results.pose_landmarks.landmark):
        # Get image dimensions
        h, w, c = img.shape
        # Convert normalized landmark coordinates to pixel values
        cx, cy = int(lm.x * w), int(lm.y * h)

        # Append landmark information to the list
        lmList.append([id, cx, cy])

        # Draw a circle around the landmark if required
        if draw:
            cv2.circle(img, (cx, cy), 7, (255, 0, 0), cv2.FILLED)

    return lmList

# Create PoseDetector instance
detector = PoseDetector()

# Open video capture
cap = cv2.VideoCapture(0)

while True:
    success, img = cap.read()

    # Detect and draw pose
    img = detector.findPose(img)
    
    # Find and print pose landmarks
    lmList = detector.findPosition(img)
    if len(lmList) != 0:
        print(lmList)

    # Display frame with FPS
    cv2.imshow("Pose Detection", img)

    # Break the loop on 'q' key press
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

# Release the video capture and close all windows
cap.release()
cv2.destroyAllWindows()
