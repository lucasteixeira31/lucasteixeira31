"""Build-time generation and full validation of the immutable animation plan."""
import hashlib
import json
from pathlib import Path

from app import asset
from prepared_renderer import compile_plan, load_plan, render_prepared, verify
from renderer import digits, EXPECTED

ROOT=Path(__file__).resolve().parent
VALUES=(0,1,42,123456,999999)

def main():
    source=asset()
    bundle=compile_plan(source)
    plan=load_plan(bundle)
    results=[]
    for value in VALUES:
        image, encodes=render_prepared(plan,value)
        verify(source,image,value)
        results.append({"value":value,"verified_frames":853,
                        "bytes":len(image),"unique_encodes":encodes,
                        "digit_mask_sha256":hashlib.sha256(digits(value).tobytes()).hexdigest()})
    proof={"schema":1,"source_sha256":EXPECTED,
           "plan_sha256":hashlib.sha256(bundle).hexdigest(),
           "plan_bytes":len(bundle),"results":results}
    (ROOT/"prepared-plan.zip").write_bytes(bundle)
    (ROOT/"prepared-proof.json").write_text(json.dumps(proof,indent=2)+"\n")
    print(json.dumps(proof),flush=True)

if __name__=="__main__":
    main()
