from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .opencv_controller import OpenCVController
import time
from pathlib import Path

import cv2
import numpy as np
import pyvips
from cv2.typing import MatLike
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage

from viewer.operations import ThresholdOp

from .types import RenderJob

#from viewer.panelsession import TimeLineNode


class StaleTimelineError(LookupError):
    """The requested history hash is no longer in the timeline (node removed/rehashed mid-render)."""


class OpenCVWorker(QObject):
    controller: OpenCVController
    running: bool
    finished = pyqtSignal()
    rendered = pyqtSignal(RenderJob, QImage)

    def __init__(self, controller: OpenCVController):
        super().__init__()
        self.controller = controller
        self.running = True
    
    def run(self):   # this is the worker loop
        while self.running:
            _, _, job = self.controller.priority_queue.get()


            if job is None:
                self.running = False
                self.finished.emit()
                return
            
            if abs(self.controller.current_index - job.index) > 8:
                continue

            #print("job accepted")
            
            base_render = self.controller.lru_cache.get(job.index)

            if base_render is None:
                base_render = self.renderQImage(job)

            try:
                result = self.applyOperations(base_render, self.controller.timeline.current.history_hash)
            except StaleTimelineError:
                # The timeline changed under us; every mutation queues a fresh job, so drop this one.
                continue

            image = (
            matLikeToQImage(result)
            )
            image.setDevicePixelRatio(job.device_pixel_ratio)

            self.rendered.emit(job, image)

    def renderQImage(self, render_job: RenderJob) -> QImage:
        #print(render_job.index)

        dpr = render_job.device_pixel_ratio
        
        # 2. Calculate PHYSICAL pixels
        phys_w, phys_h = int(render_job.resolution[0] * dpr), int(render_job.resolution[1] * dpr)

        path = self.controller.image_paths[render_job.index]
        start_time = time.perf_counter()
        try:
            img = self.read_jp2(path, phys_w, phys_h)
        except (OSError, ValueError) as e:
            print("read exception" + str(e))
            img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        elapsed = time.perf_counter() - start_time
        self.controller.lru_cache.put(render_job.index, img)
        
        print(f"DEBUG: Loaded in {elapsed:.4f}s")
    
        return img
    
    def read_jp2(self, path: str, target_width: int, target_height: int) -> MatLike:

        absolute_path = str(Path(path).resolve())

        #thumbnail for wicked fast loading
        vips_img = pyvips.Image.thumbnail(absolute_path, target_width, height=target_height, size="force")

        #vips_img = pyvips.Image.new_from_file(absolute_path, access="sequential", shrink=2)
        # Convert to NumPy (This is where the actual parallel decoding happens)
        img_np = np.ndarray(
        buffer=vips_img.write_to_memory(),
        dtype=np.uint8,
        shape=[vips_img.height, vips_img.width, vips_img.bands]
        )
        
        validateImg(img_np)

        return img_np
    
    def applyOperations(self, img: MatLike, target_hash: int) -> MatLike:
        node = self.controller.timeline.tail #root node
        current_hash = target_hash
        base_img = img

        #print(str(self.controller.timeline.timeline_size))

        while node.history_hash != current_hash:
            if node.next is None:
                # Reached the end of the chain without finding the target: it was removed
                # (or we are holding a detached node). Looping here would hang the worker forever.
                raise StaleTimelineError(current_hash)
            node = node.next
            #TODO refactor application of threshold strength!
            if isinstance(node.op, ThresholdOp):
                img = self.applyOperations(base_img, node.findStartOfStack())
                img = node.op.apply(img, node.strength)
            else:
                img = node.op.apply(img, node.strength)

        return img
        

def validateImg(img: MatLike):
    if img.dtype != np.uint8:
        raise TypeError("Expected uint8 image")
    if img.ndim not in (2, 3): 
        raise ValueError("Not an image") 
    if img.ndim == 3 and img.shape[2] not in (3, 4): 
        raise ValueError("Unsupported channel count")        

def matLikeToQImage(img: np.ndarray) -> QImage:
    h, w = img.shape[:2]
    # If 2D array, it's grayscale. If 3D, check the last dimension RGB vs RGBA
    bands = img.shape[2] if img.ndim == 3 else 1
    
    if bands == 1:
        fmt = QImage.Format.Format_Grayscale8
    elif bands == 3:
        fmt = QImage.Format.Format_RGB888
    elif bands == 4:
        fmt = QImage.Format.Format_RGBA8888
    else:
        raise ValueError(f"Unsupported bands: {bands}")

    return QImage(img.data, w, h, img.strides[0], fmt).copy()


def handleChannelOrder(img: MatLike) -> MatLike:
    # Grayscale
    if img.ndim == 2:
        rgb = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)

    # Color
    elif img.ndim == 3:
        if img.shape[2] == 3:
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        elif img.shape[2] == 4:
            rgb = cv2.cvtColor(img, cv2.COLOR_BGRA2RGB)
        else:
            raise ValueError("Unsupported channel count")

    else:
        raise ValueError("Unsupported image dimensionality")
    
    return rgb

def print_debug(render_job, image, dpr, phys_w, phys_h):
    # --- WORKER DEBUG ---
    print(f"\n[Worker: {render_job.index}]")
    print(f"  - Requested Logical: {render_job.resolution[0]}x{render_job.resolution[1]}")
    print(f"  - Target Physical (DPR {dpr}): {phys_w}x{phys_h}")
    print(f"  - Actual Buffer Size: {image.width()}x{image.height()}")
    print(f"  - QImage Object DPR: {image.devicePixelRatio()}")
