"""Select a deterministic subset of already quality-gated optimization rows.
Goal is saved DDS payload bytes, not physical memory residency. Greedy quality
loss per byte; this is not a global optimal knapsack solution.
"""
import math

def select(rows, target_saved_bytes):
    if not isinstance(target_saved_bytes,int) or target_saved_bytes<0:
        raise ValueError('target savings must be nonnegative integer bytes')
    def rank(r):
        m=r['metrics'];ssim=m['ssim'];psnr=m['psnr_db']
        if not (0<=ssim<=1 and math.isfinite(psnr) and psnr>0 and r['saved_bytes']>0):
            raise ValueError('invalid candidate metric')
        # Prefer low estimated distortion for each byte saved. Exact
        # candidates naturally rank first; deterministic tie breaks.
        loss=(1-ssim)+10**(-psnr/10)
        if ssim==1 and psnr==99:loss=0
        return loss/r['saved_bytes'],-r['saved_bytes'],r['file']
    ordered=sorted(rows,key=rank)
    if target_saved_bytes==0:return ordered
    selected=[];saved=0
    for row in ordered:
        selected.append(row);saved+=row['saved_bytes']
        if saved>=target_saved_bytes:break
    return selected
