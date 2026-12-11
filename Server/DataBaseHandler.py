import os
import threading
from dotenv import load_dotenv
from supabase import create_client, Client
##Not sure what to do withthese

##Table names 
AI_CONVOS = "AI_Conversations"
ASSIGNMENT = "ASSIGNMENT"
COURSE = "COURSE"
ENROLLMENT = "Enrollment"
SUBMISSION = "Submission"
USER = "USER"
SESSIONS = "Review_Sessions"
EVENTS = "PathB_Events"          # append-only Path B event log (Server/setup_pathb.sql)

#AI_CONVO Table names
AI_CONVO_ID = "id"
AI_CONVO_CREATED_AT = "created_at"
AI_CONVO_SUBMISSION = "Submission_id"
AI_CONVO_RESPONSES = "Responses"
AI_CONVO_TOKENS_USED = "Tokens_used"
AI_CONVO_EVAL_SCORE = "Evaluation_score"
AI_CONVO_AI_SCORE = "AI_Score"
#ASSIGNMENT table names
ASSIGNMENT_ID = "id"
ASSIGNMENT_CREATED = "created_at"
ASSIGNMENT_COURSE_ID = "Course_id"
ASSIGNMENT_TEACHER_ID = "Teacher_id"
ASSIGNMENT_RESOURCE_LINK = "resource_link"
ASSIGNMENT_RUBRIK = "rubrik_link"
ASSIGNMENT_DESCRIPTION = "Description"

#COURSE
COURSE_ID = "id"
COURSE_CREATED = "created_at"
COURSE_TEACHER_ID = "Teacher_ID"
COURSE_NAME = "Course_Name"

#ENROLLMENT
ENROLL_COURSE_ID = "Course_id"
ENROLL_STUDENT_ID = "Student_id"
#SUBMISSION
SUB_ID = "id"
SUB_ASSIGN_ID = "Assign_id"
SUB_STUDENT_ID = "Student_id"
SUB_SUBMISSION_LINK = "Submission_link"
#USER
USER_ID = "id"
USER_CREATED = "CREATED_AT"
USER_NAME = "NAME"
USER_ROLE = "ROLE"
USER_AUTH_ID = "AUTH_ID"   # the Supabase login (auth.users.id); unique, deleting the login deletes the row
#REVIEW_SESSIONS (WS4 session state, one row per submission)
SESSION_ID = "id"
SESSION_SUB_ID = "submission_id"
SESSION_USER_ID = "user_id"
SESSION_ASSIGN_ID = "assignment_id"
SESSION_ATTEMPT = "attempt_number"
SESSION_ROUTE = "route"
SESSION_REASON = "reason_code"
SESSION_PATH = "path"
SESSION_STATUS = "status"
SESSION_CURRENT_Q = "current_question"
SESSION_RETRY = "retry_number"
SESSION_QUESTIONS = "questions"
SESSION_SCORES = "scores"
SESSION_EVAL_VERSION = "evaluator_version"
SESSION_EVALUATION = "evaluation"          # the full eval-record/1.0 (setup_pathb.sql)
SESSION_SOURCE_HASH = "source_hash"
SESSION_ASSIGN_VERSION = "assignment_version"

class DataBaseHandler:
    def __init__(self):
        ##initilaizing the Supabase enviornment and importing the Keys so the website can be active
        load_dotenv()
        ##setting keys
        self.url: str = os.environ.get("SUPABASE_URL")
        self.key: str = os.environ.get("SUPABASE_SECRET_KEY")
        self._local = threading.local()

    @property
    def supabase(self) -> Client:
        ## One Supabase client PER THREAD. The server answers browser requests on worker threads
        ## (WebSocketServer: asyncio.to_thread), and one shared client (HTTP/2 over a single
        ## connection) is not thread safe: with two browsers open at once, requests failed with
        ## "[WinError 10035] A non-blocking socket operation could not be completed immediately".
        client = getattr(self._local, "client", None)
        if client is None:
            client = self._local.client = create_client(self.url, self.key)
        return client

## Helper functions 
    def _select(self, table, column, value):
        response = self.supabase.table(table).select("*").eq(column, value).execute()
        return response.data

    def _upsert(self, table, row):
        response = self.supabase.table(table).upsert([row]).execute()
        return response.data 

    @staticmethod
    def one(rows):
        return rows[0] if rows else None
## Getting Functions
    def getUser(self, UserID):
        return self._select(USER, USER_ID, UserID)
        # ###Get data from the user using their ID and create a user object then return it
        # ##user will need data need a function that converts the object into a json or other object.
        # print(UserID)
        # try:
        #     ## temp = self.supabase.table(tablename).select("*").eq(columnName, value).execute()
        #     temp = self.supabase.table(USER).select("*").eq(USER_ID,UserID ).execute()
        #     data =  temp.data if hasattr(temp,"data") else temp
        #     return data
        # except Exception as e:
        #     return {"error": f"Get User DBH error :{e}"}
    
    def getUserByAuth(self, authId):
        return self._select(USER, USER_AUTH_ID, str(authId))

    def getEnrollmentByUser(self, studentID):
        ##Search the enrollment table for the users classes
        return self._select(ENROLLMENT, ENROLL_STUDENT_ID, studentID)
        # try:
        #     temp = self.supabase.table(ENROLLMENT).select("*").eq(ENROLL_STUDENT_ID, studentID).execute()
        #     data = temp.data if hasattr(temp, 'data') else temp
        #     return data
        # except Exception as e:
        #     return {"Error": f"getEnrollmentByUSer DBH Error: {e}"}

    def getEnrollmentByCourse(self, courseID):
        ##Search the Enrolment in the course
        return self._select(ENROLLMENT, ENROLL_COURSE_ID, courseID)
        # try:
        #     temp = self.supabase.table(ENROLLMENT).select("*").eq(ENROLL_COURSE_ID, courseID).execute()
        #     data = temp.data if hasattr(temp, 'data') else temp
        #     return data
        # except Exception as e:
        #     return {"Error": f"getEnrollmentByCourse DBH Error: {e}"}
        
    #get courses by teacher
    def getCourseByTeacher(self, teacherID):
        return self._select(COURSE, COURSE_TEACHER_ID, teacherID)
        # try:
        #     temp = self.supabase.table(COURSE).select('*').eq(COURSE_TEACHER_ID, teacherID).execute()
        #     data = temp.data if hasattr(temp, 'data') else temp
        # except Exception as e:
        #     return {"Error": f"getCourseByTeacher DBH Error: {e}"}

    #get Coruses by id / name
    def getCoursebyId(self, courseId):
        return self._select(COURSE, COURSE_ID, courseId)
        # try:
        #     temp = self.supabase.table(COURSE).select('*').eq(COURSE_ID, courseId).execute()
        #     data = temp.data if hasattr(temp, 'data') else temp            
        # except Exception as e:
        #     return {"Error": f"getCourseById DBH Error: {e}"}
    #get AssignmenetByCourse
    def getAssignmentByCourse(self, courseId):
        return self._select(ASSIGNMENT, ASSIGNMENT_COURSE_ID, courseId)
        # try:
        #     temp = self.supabase.table(ASSIGNMENT).select('*').eq(ASSIGNMENT_COURSE_ID, courseId).execute()
        #     data = temp.data if hasattr(temp, 'data') else temp                       
        # except Exception as e:
        #     return {"Error": f"getAssignmentByCourse DBH Error: {e}"}



    #get Assignment
    def getAssignment(self, AssignmentId):
        return self._select(ASSIGNMENT, ASSIGNMENT_ID, AssignmentId)
        # try:
        #     temp = self.supabase.table(ASSIGNMENT).select('*').eq(ASSIGNMENT_ID, AssignmentId).execute()
        #     data = temp.data if hasattr(temp, 'data') else temp                       
        # except Exception as e:
        #     return {"Error": f"getAssignment DBH Error: {e}"}
    def getSubmission(self, SubmissionID):
        return self._select(SUBMISSION, SUB_ID, SubmissionID)

    ## Path B: a student's versions of one assignment, newest first (re-tests carry the hint ladder forward)
    def getSubmissionsFor(self, assignmentId, studentId):
        response = (self.supabase.table(SUBMISSION).select("*").eq(SUB_ASSIGN_ID, assignmentId)
                    .eq(SUB_STUDENT_ID, studentId).order(SUB_ID, desc=True).execute())
        return response.data

    ## Teacher progress: every submission for a set of assignments
    def getSubmissionsByAssignments(self, assignmentIds):
        if not assignmentIds:
            return []
        return self.supabase.table(SUBMISSION).select("*").in_(SUB_ASSIGN_ID, list(assignmentIds)).execute().data

    def getAiConversationsByIds(self, ids, chunk=100):
        ids, rows = list(ids), []
        for i in range(0, len(ids), chunk):
            rows += (self.supabase.table(AI_CONVOS).select(f"{AI_CONVO_ID},{AI_CONVO_RESPONSES}")
                     .in_(AI_CONVO_ID, ids[i:i + chunk]).execute().data)
        return rows

    def getUsersByIds(self, ids):
        if not ids:
            return []
        return self.supabase.table(USER).select(f"{USER_ID},{USER_NAME}").in_(USER_ID, list(ids)).execute().data

    #get AI_Conversation
    def getAiConversation(self,aiConvoID):
        return self._select(AI_CONVOS, AI_CONVO_ID, aiConvoID)
        # try:
        #     temp = self.supabase.table(ASSIGNMENT).select('*').eq(ASSIGNMENT_ID, AssignmentId).execute()
        #     data = temp.data if hasattr(temp, 'data') else temp                       
        # except Exception as e:
        #     return {"Error": f"getAssignment DBH Error: {e}"}            
    #Get Submission

##Creating 
    def createUser(self,userDataJson):
        return self._upsert(USER, userDataJson)
        # try:
        #     response = self.supabase.table(USER).upsert([userDataJson]).execute()
        #     return {"data":response.data}
        # except Exception as e:
        #     ##I was uisng this section for mostly bug fixing
        #     return {"error": f"Create User DBH error :{e}"}

    def createCourse(self, CourseDataJson):
        return self._upsert(COURSE, CourseDataJson)
        # try: 
        #     response = self.supabase.table(COURSE).upsert([CourseDataJson]).execute()
        #     return {"data": response.data}
        # except Exception as e:
        #     return {"error": f"create Course DBH error :{e}"}

    def setEnrollment(self, enrollmentData):
        return self._upsert(ENROLLMENT, enrollmentData)
        # try: 
        #     response = self.supabase.table(ENROLLMENT).upsert([enrollmentData]).execute()
        #     return {"data": response.data}
        # except Exception as e:
        #     return {"error": f"create Course DBH error :{e}"}
    
    def createSubmission(self, assignmentId, studentId, submissionLink):
        ## insert (not upsert) so a new submission can never overwrite an old one
        response = self.supabase.table(SUBMISSION).insert([{
            SUB_ASSIGN_ID: assignmentId,
            SUB_STUDENT_ID: studentId,
            SUB_SUBMISSION_LINK: submissionLink,
        }]).execute()
        return response.data

    def createAIConversation(self, id, history, tokensUsed):
        response = self.supabase.table(AI_CONVOS).insert([{
            ## the conversation shares its id with the submission (CONVOID == SUBMISSIONID),
            ## same as databbaseSeeder.py, so getAiConversation(submission_id) can find it again
            AI_CONVO_ID: id,
            AI_CONVO_RESPONSES: history ,
            AI_CONVO_TOKENS_USED: tokensUsed, 
        }]).execute()
        return response.data

    def updateAIConversation(self, convoId, history, tokensUsed):
        response = self.supabase.table(AI_CONVOS).update({
            AI_CONVO_RESPONSES:history,
            AI_CONVO_TOKENS_USED: tokensUsed
        }).eq(AI_CONVO_ID, convoId).execute()
        return response.data

##Review sessions (WS4)
    def getSession(self, submissionId):
        return self._select(SESSIONS, SESSION_SUB_ID, submissionId)

    def countAttempts(self, userId, assignmentId):
        """How many sessions this student already has for this assignment."""
        response = (self.supabase.table(SESSIONS).select(SESSION_ID)
                    .eq(SESSION_USER_ID, userId).eq(SESSION_ASSIGN_ID, assignmentId).execute())
        return len(response.data)

    def saveSession(self, row):
        """Create the session for row["submission_id"], or update it if it exists.
        Columns not in `row` keep their current values."""
        response = self.supabase.table(SESSIONS).upsert([row], on_conflict=SESSION_SUB_ID).execute()
        return response.data

    def updateSession(self, submissionId, changes):
        response = self.supabase.table(SESSIONS).update(changes).eq(SESSION_SUB_ID, submissionId).execute()
        return response.data

    def getSessionsByIds(self, submissionIds, chunk=100):
        ids, rows = list(submissionIds), []
        for i in range(0, len(ids), chunk):
            rows += self.supabase.table(SESSIONS).select("*").in_(SESSION_SUB_ID, ids[i:i + chunk]).execute().data
        return rows

##Path B event log (append-only; guide P2-FR-11)
    def logEvent(self, submissionId, studentId, assignmentId, eventType, payload, actor="system",
                 model=None, promptVersion=None, policyVersion=None):
        """Never raises: a logging problem must not break the student's session."""
        try:
            self.supabase.table(EVENTS).insert([{
                "submission_id": submissionId, "student_id": studentId, "assignment_id": assignmentId,
                "type": eventType, "payload": payload, "actor": actor, "model": model,
                "prompt_version": promptVersion, "policy_version": policyVersion,
            }]).execute()
        except Exception as e:
            print(f"Could not log Path B event {eventType!r} (has Server/setup_pathb.sql been run?): {e}")

    def eventsForAssignment(self, assignmentId):
        """Every Path B event of one assignment (submission events and settings changes), oldest first."""
        return (self.supabase.table(EVENTS).select("*").eq("assignment_id", assignmentId)
                .order("id").execute().data)

    def eventsFor(self, submissionIds):
        if not submissionIds:
            return []
        return (self.supabase.table(EVENTS).select("*").in_("submission_id", list(submissionIds))
                .order("id").execute().data)
