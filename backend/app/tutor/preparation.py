"""Prepare the first solver plan without delivering help or recording a turn."""

from concurrent.futures import CancelledError, ThreadPoolExecutor, TimeoutError as FutureTimeout
from copy import deepcopy
import logging
import os
from threading import BoundedSemaphore, Lock
from time import monotonic

from app.db import tutor_sessions as records
from app.db.solution_records import solution_connection
from app.performance import StageTimer, emit
from .telemetry import counters


logger = logging.getLogger(__name__)
PREPARATION_TTL_SECONDS = 300
MAX_ENTRIES = 32


class TutorPreparation:
    def __init__(self, database, *, prepare=None):
        self.database = database
        self.prepare = prepare or self._prepare
        self._lock = Lock()
        self._capacity = BoundedSemaphore(4)
        self._jobs = {}
        self._executor = None
        self._closed = False

    def schedule(self, session_id, owner_id, revision=0):
        if revision != 0 or os.getenv('DIDGO_TUTOR_PREPARE_ENABLED', '1') == '0':
            return False
        key = (owner_id, session_id, revision)
        with self._lock:
            now = monotonic()
            for old, (created, future) in list(self._jobs.items()):
                if future.done() and now - created > PREPARATION_TTL_SECONDS:
                    del self._jobs[old]
            if self._closed or key in self._jobs or not self._capacity.acquire(blocking=False):
                return False
            while len(self._jobs) >= MAX_ENTRIES:
                old = next((k for k, (_, future) in self._jobs.items() if future.done()), None)
                if old is None:
                    self._capacity.release()
                    return False
                del self._jobs[old]
            if self._executor is None:
                self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='tutor-prepare')
            try:
                future = self._executor.submit(self._work, session_id, owner_id)
            except RuntimeError:
                self._capacity.release()
                return False
            future.add_done_callback(lambda _future: self._capacity.release())
            self._jobs[key] = (now, future)
        return True

    def _work(self, session_id, owner_id):
        timer = StageTimer('tutor-prepare')
        usage, status = {}, 'skipped'
        try:
            result = self.prepare(session_id, owner_id)
            if isinstance(result, dict):
                usage, status = result.get('usage') or {}, 'ok'
            return result
        except Exception as error:
            # A failed optional preparation must not disable the normal tutor.
            usage, status = getattr(error, 'turn_usage', None) or {}, 'failed'
            logger.warning('풀이 사전 준비를 완료하지 못했어요: %s', type(error).__name__)
            return None
        finally:
            emit({**timer.sample(status), 'counts': counters(usage)})

    def for_turn(self, session_id, owner_id, reservation):
        key = (owner_id, session_id, reservation['revision'])
        with self._lock:
            entry = self._jobs.get(key)
        if entry is None:
            return None
        future = entry[1]
        # A foreground request must not queue behind another student's warm-up.
        if not future.running() and not future.done() and future.cancel():
            return None
        try:
            prepared = future.result(timeout=420)
        except CancelledError:
            return None
        except FutureTimeout:
            from .inference import TutorModelError
            raise TutorModelError('풀이 사전 준비가 아직 끝나지 않았어요. 잠시 후 다시 시도해 주세요.') from None
        if prepared is None:
            return None
        from .visual_solver import input_key
        if prepared['problem_key'] != input_key(reservation['problem']):
            return None
        # run_visual_turn also rechecks the loaded image key and solver identity.
        return deepcopy(prepared['visual_solution'])

    def _prepare(self, session_id, owner_id):
        from .session_evidence import collect_evidence
        from .session_service import run_turn
        from .text_fallback import configured_terra_timeout, select_route
        from .visual_classification import classification_blocked, needs_visual_classification
        from .visual_input import load_visual_images
        from .visual_solver import input_key

        if configured_terra_timeout() is None:
            return None
        with solution_connection(self.database) as connection:
            captured = records.preparation_input(connection, session_id=session_id, owner_id=owner_id)
        if captured is None:
            return None
        problem, state = captured['problem'], captured['state']
        if needs_visual_classification(problem) and classification_blocked(problem):
            return None  # Type advice is independent; do not add another paid review here.
        request = {'intent': 'hint', 'student_text': '', 'steps': [], 'work_input_mode': 'keyboard'}
        observation = collect_evidence({'problem': problem, 'state': state, 'request': request})
        route = select_route(problem, observation, student_images=[], assessment_submission=False,
                             allow_text_fallback=True, text_client_available=False)
        if route == 'local':
            return None  # Local checks have no solver plan to precompute.
        problem_key = input_key(problem)
        problem['session_id'] = session_id

        def load_images(value):
            return load_visual_images(self.database, owner_id=owner_id, problem=value)

        if problem.get('geometry_image') and not problem.get('visual_problem_package'):
            from .geometry_assets import geometry_image
            diagram = problem['geometry_image']
            problem['_visual_images'] = [{'id': 'geometry-source', 'kind': 'figure',
                'source': 'curated_problem_image', 'sha256': diagram['sha256'],
                'data': geometry_image(diagram['question_id'], diagram['sha256'])}]
        result = run_turn(problem, state, [], request, load_problem_images=load_images)
        cache = result['state'].get('visual_solution')
        if not cache or cache.get('solution', {}).get('status') != 'ready':
            return None
        with solution_connection(self.database, write=True) as connection:
            records.save_preparation(connection, session_id=session_id, owner_id=owner_id,
                                     captured=captured, visual_solution=cache)
        return {'problem_key': problem_key, 'visual_solution': cache,
                'usage': result['response'].get('usage') or {}}

    def shutdown(self):
        with self._lock:
            self._closed = True
            executor = self._executor
            self._jobs.clear()
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)
