"""In-memory Dojah stand-in with the documented response shapes."""

from kyc.dojah import DojahNotFound


class FakeDojah:
    def __init__(self):
        self.calls = []
        self.record_first_name = "ADA"
        self.record_last_name = "OBI"
        self.not_found = set()
        self.record_dob = "1995-04-12"  # matches the test PROFILE
        self.liveness_check = True
        self.liveness_probability = 95
        self.face_detected = True
        self.multiface = False
        self.selfie_match = True
        self.selfie_confidence = 99.5
        self.fail = {}

    def _record(self, method, **kwargs):
        self.calls.append((method, kwargs))
        queue = self.fail.get(method)
        if queue:
            raise queue.pop(0)

    def _identity_record(self):
        return {"first_name": self.record_first_name.title(), "last_name": self.record_last_name.title(),
                "middle_name": "", "date_of_birth": self.record_dob, "photo": "x"}

    def lookup_bvn(self, bvn):
        self._record("lookup_bvn", bvn=bvn)
        if bvn in self.not_found:
            raise DojahNotFound("not found", status=404)
        return {"bvn": bvn, **self._identity_record()}

    def lookup_nin(self, nin):
        self._record("lookup_nin", nin=nin)
        if nin in self.not_found:
            raise DojahNotFound("not found", status=404)
        return self._identity_record()

    def _selfie(self):
        return {"selfie_verification": {"confidence_value": self.selfie_confidence, "match": self.selfie_match}}

    def verify_bvn_selfie(self, bvn, selfie_image, threshold):
        self._record("verify_bvn_selfie", bvn=bvn, threshold=threshold)
        return {"bvn": "masked", **self._selfie()}

    def verify_nin_selfie(self, nin, selfie_image, threshold):
        self._record("verify_nin_selfie", nin=nin, threshold=threshold)
        return {"nin": "masked", **self._selfie()}

    def liveness(self, image):
        self._record("liveness")
        return {
            "face": {"face_detected": self.face_detected, "multiface_detected": self.multiface, "message": ""},
            "liveness": {"liveness_check": self.liveness_check, "liveness_probability": self.liveness_probability},
        }
