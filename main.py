import cv2
import mediapipe as mp
import time
from enum import Enum
from plyer import notification
import pyautogui
import pygame
from twilio.rest import Client
import os
from dotenv import load_dotenv

load_dotenv()

class FocusState(Enum):
    FOCUSED = 1
    DISTRACTED = 2
#this is getting the env variables for twilio
TWILIO_ACCOUNT_SID = os.getenv('TWILIO_ACCOUNT_SID')
TWILIO_AUTH_TOKEN = os.getenv('TWILIO_AUTH_TOKEN')
TWILIO_PHONE_NUMBER = os.getenv('TWILIO_PHONE_NUMBER')  
YOUR_REAL_PHONE_NUMBER = os.getenv('YOUR_REAL_PHONE_NUMBER') 

ENABLE_SMS = False  # false for testing and if you do not wanna pay for twilio

#twilio client initi
try:
    if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
        twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        twilio_active = True
    else:
        twilio_active = False
except Exception:
    twilio_active = False

#below is the thresholds variables for the distracted to non distracted and good posture vs nonn good
#tweakable as you wish
WINDOW_NAME = "LumbarJack"

#focus thresholds
YAW_AWAY_THRESHOLD = 2.0    
YAW_BACK_THRESHOLD = 1.4    
PITCH_DOWN_THRESHOLD = 0.45 
PITCH_UP_THRESHOLD = 2.0    
EYES_CLOSED_THRESHOLD = 0.16 

#posture thresholds
SLOUCH_DROP_THRESHOLD = 0.85 
SLOUCH_FIX_THRESHOLD = 0.93  
TOO_CLOSE_THRESHOLD = 1.35 
TOO_CLOSE_FIX = 1.20       

POSTURE_COOLDOWN = 10.0 #cool down to lower the spam of notifications

#init of hollistic model of mediapipe and drawing which looks cool as is helpful as well as capture
mp_holistic = mp.solutions.holistic
mp_drawing = mp.solutions.drawing_utils
holistic = mp_holistic.Holistic(min_detection_confidence=0.5, min_tracking_confidence=0.5)
cap = cv2.VideoCapture(0)

pygame.mixer.init()

#variables for states
current_state = FocusState.FOCUSED
baseline_posture = None
baseline_shoulder_width = None
calibrating_frames = 0
MAX_CALIB_FRAMES = 50

#this is as an attempt to avoid spamming, variables used below
is_slouching = False
slouch_notified = False
is_too_close = False
too_close_notified = False
last_posture_notify_time = 0 

#timer to go from one "punishmenet" to the next desktop noti to sms to audio
distraction_timer = None
state_entered_time = time.time()
last_sms_time = 0 
SMS_COOLDOWN_SECONDS = 60 
sms_sent_this_distraction = False
audio_played_this_distraction = False

print("started lumbarjack calibration first")

#this is the main loop opens camera
while cap.isOpened():
    ret, frame = cap.read()
    if not ret: break
    
    frame = cv2.flip(frame, 1)
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    results = holistic.process(rgb_frame)

    yaw_ratio = 1.0 
    pitch_ratio = 1.0
    avg_ear = 1.0 
    distraction_reason = "" 

    #the drawing f skeleton used for debuggin plus looks cool
    if results.face_landmarks:
        mp_drawing.draw_landmarks(frame, results.face_landmarks, mp_holistic.FACEMESH_CONTOURS,
            mp_drawing.DrawingSpec(color=(0, 255, 0), thickness=1, circle_radius=1),
            mp_drawing.DrawingSpec(color=(0, 255, 0), thickness=1, circle_radius=1))
    if results.pose_landmarks:
        mp_drawing.draw_landmarks(frame, results.pose_landmarks, mp_holistic.POSE_CONNECTIONS,
            mp_drawing.DrawingSpec(color=(255, 165, 0), thickness=2, circle_radius=2),
            mp_drawing.DrawingSpec(color=(255, 255, 255), thickness=2, circle_radius=2))

    # face model here pitch yaw and the eye aspect ratio or ear
    #gets the appropirate landmarks and does vector math to figure out position of face
    if results.face_landmarks:
        face = results.face_landmarks.landmark
        
        nose = face[1]; left_cheek = face[234]; right_cheek = face[454]
        forehead = face[10]; chin = face[152]

        left_dist = abs(nose.x - left_cheek.x)
        right_dist = abs(right_cheek.x - nose.x)
        if right_dist > 0.001 and left_dist > 0.001: 
            raw_yaw = left_dist / right_dist
            yaw_ratio = raw_yaw if raw_yaw > 1.0 else (1.0 / raw_yaw)

        up_dist = abs(nose.y - forehead.y)
        down_dist = abs(chin.y - nose.y)
        if up_dist > 0.001: pitch_ratio = down_dist / up_dist

        left_eye_v = abs(face[159].y - face[145].y)
        left_eye_h = abs(face[133].x - face[33].x) + 0.001
        left_ear = left_eye_v / left_eye_h

        right_eye_v = abs(face[386].y - face[374].y)
        right_eye_h = abs(face[263].x - face[362].x) + 0.001
        right_ear = right_eye_v / right_eye_h

        avg_ear = (left_ear + right_ear) / 2.0

    #similiar process as face gets info for slouching and how far you are from the screen math is followable
    if results.pose_landmarks:
        pose = results.pose_landmarks.landmark
        
        left_sh_y = pose[mp_holistic.PoseLandmark.LEFT_SHOULDER.value].y
        right_sh_y = pose[mp_holistic.PoseLandmark.RIGHT_SHOULDER.value].y
        left_sh_x = pose[mp_holistic.PoseLandmark.LEFT_SHOULDER.value].x
        right_sh_x = pose[mp_holistic.PoseLandmark.RIGHT_SHOULDER.value].x
        nose_y = pose[mp_holistic.PoseLandmark.NOSE.value].y
        
        avg_shoulder_y = (left_sh_y + right_sh_y) / 2
        shoulder_width = abs(right_sh_x - left_sh_x) + 0.001
        current_posture = (avg_shoulder_y - nose_y) / shoulder_width

        # cailbration to get a baseline of the usual sittin position and compare from then on
        if calibrating_frames < MAX_CALIB_FRAMES:
            baseline_posture = current_posture if baseline_posture is None else (baseline_posture + current_posture) / 2
            baseline_shoulder_width = shoulder_width if baseline_shoulder_width is None else (baseline_shoulder_width + shoulder_width) / 2
            calibrating_frames += 1
            cv2.putText(frame, "CALIBRATING SO SIT NATURALLY", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 255), 2)
            cv2.imshow(WINDOW_NAME, frame)
            cv2.waitKey(1)
            continue

        # slouch check here
        if current_posture < (baseline_posture * SLOUCH_DROP_THRESHOLD):
            is_slouching = True
        elif current_posture > (baseline_posture * SLOUCH_FIX_THRESHOLD):
            is_slouching = False 
            slouch_notified = False 

        #distance from camera check here
        if shoulder_width > (baseline_shoulder_width * TOO_CLOSE_THRESHOLD):
            is_too_close = True
        elif shoulder_width < (baseline_shoulder_width * TOO_CLOSE_FIX):
            is_too_close = False
            too_close_notified = False 

        #below is to deter some of the notification spam problem from crossing back and forth from 
        #threshold to threshold
        issues = []
        if is_slouching and not slouch_notified:
            issues.append("Sit up straight")
            
        if is_too_close and not too_close_notified:
            issues.append("Back away from screen")
            
        if issues: 
            #10s cooldown as stated above to lower spam
            if time.time() - last_posture_notify_time > POSTURE_COOLDOWN:
                notification.notify(
                    title="LumbarJack Posture App", 
                    message=" & ".join(issues) + "!", 
                    timeout=3
                )
                # locks states so that they dont fire again for a period
                if is_slouching: slouch_notified = True
                if is_too_close: too_close_notified = True
                
                last_posture_notify_time = time.time() # reset 10s timer

    # focusing logic right here below
    is_looking_away = False
    
    if not results.face_landmarks:
        is_looking_away = True
        distraction_reason = "NO FACE"
    elif avg_ear < EYES_CLOSED_THRESHOLD: 
        is_looking_away = True
        distraction_reason = "PHONE / EYES CLOSED"
    elif pitch_ratio < PITCH_DOWN_THRESHOLD:
        is_looking_away = True
        distraction_reason = "HEAD DOWN"
    elif pitch_ratio > PITCH_UP_THRESHOLD:
        is_looking_away = True
        distraction_reason = "HEAD UP"
    elif yaw_ratio > YAW_AWAY_THRESHOLD:
        is_looking_away = True
        distraction_reason = "LOOKING AWAY"

    if current_state == FocusState.FOCUSED:
        if is_looking_away:
            if distraction_timer is None: 
                distraction_timer = time.time() 
            elif time.time() - distraction_timer > 2.5: 
                print(f"NOW YOU ARE DISTRACTED ({distraction_reason})")
                pyautogui.press('space') # the media interrup button
                current_state = FocusState.DISTRACTED
                
                state_entered_time = time.time()
                sms_sent_this_distraction = False
                audio_played_this_distraction = False

                notification.notify(
                    title="FOCUS LOST", 
                    message=f"Distracted: {distraction_reason}. LOCK BACK IN!", 
                    timeout=3
                )
        else:
            distraction_timer = None 

    elif current_state == FocusState.DISTRACTED:
        time_in_state = time.time() - state_entered_time

        # this is the twilio sms integrattion below
        if time_in_state >= 10.0 and not sms_sent_this_distraction:
            
            print("SMS MESSAGE SENT\n")
    
            
            if ENABLE_SMS and twilio_active:
                if time.time() - last_sms_time > SMS_COOLDOWN_SECONDS:
                    try:
                        twilio_client.messages.create(
                            body="LUMBARJACK ALERT. You've been distracted for 10 seconds. YOU BETTER LOCK IN!!!",
                            from_=TWILIO_PHONE_NUMBER,
                            to=YOUR_REAL_PHONE_NUMBER
                        )
                        last_sms_time = time.time()
                    except Exception: pass
            sms_sent_this_distraction = True 

        # this is the audio that gets played after 30 seconds
        if time_in_state >= 30.0 and not audio_played_this_distraction:
            
            print("AUDIO PLAYED\n")
            
            try:
                pygame.mixer.music.load("lock_in.mp3") 
                pygame.mixer.music.play()
            except Exception as e:
                print(f"(Audio failed to play: Make sure lock_in.mp3 is in the folder. Error: {e})")
                pass
            audio_played_this_distraction = True

        # this is the resum logic if now is focused
        if not is_looking_away and yaw_ratio < YAW_BACK_THRESHOLD and avg_ear > EYES_CLOSED_THRESHOLD:
            print("NOW YOU ARE FOCUSED, RESUMING")
            pyautogui.press('space') #presses space to continue the video
            current_state = FocusState.FOCUSED
            state_entered_time = time.time() 
            distraction_timer = None

    # closest thing to ui, gives information on status of focus yaw pitch EAR, current body position warnings
    state_color = (0, 255, 0) if current_state == FocusState.FOCUSED else (0, 0, 255)
    cv2.putText(frame, f"STATUS: {current_state.name}", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, state_color, 3)
    
    cv2.putText(frame, f"Yaw: {yaw_ratio:.2f} | Pitch: {pitch_ratio:.2f} | EAR: {avg_ear:.2f}", (50, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)

    if current_state == FocusState.DISTRACTED:
        cv2.putText(frame, f"REASON: {distraction_reason}", (50, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
    
    if is_slouching:
        cv2.putText(frame, "STOP SLOUCHING!", (50, 150), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 165, 255), 3)
    if is_too_close:
        cv2.putText(frame, "YOU'RE TOO CLOSE TO SCREEN", (50, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 165, 255), 2)

    cv2.imshow(WINDOW_NAME, frame)
    if cv2.waitKey(10) & 0xFF == ord('q'): break #q to exit

cap.release()
cv2.destroyAllWindows()
