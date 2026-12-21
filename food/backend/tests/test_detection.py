"""Regression tests for multi-region food detection and its fallbacks."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import detection  # noqa: E402
from detection import Detection, FoodDetector, PlateEstimate  # noqa: E402


class TestFoodDetector(unittest.TestCase):
    def test_segmentation_preserves_small_nearby_food_regions(self):
        shape = (100, 100)
        labels = np.zeros(shape, dtype=np.int32)
        labels[20:70, 20:70] = 1
        labels[40:55, 72:87] = 2
        food = labels > 0
        lab = np.zeros((*shape, 3), dtype=np.float32)
        lab[labels == 1] = (50.0, 40.0, -20.0)
        lab[labels == 2] = (50.0, -30.0, 20.0)
        prepared = SimpleNamespace(height=shape[0], width=shape[1], lab=lab)
        plate = PlateEstimate(
            center=(50.0, 50.0),
            radius_px=50.0,
            mask=np.ones(shape, dtype=bool),
            detected=True,
            diameter_cm=26.0,
        )

        with (
            patch.object(detection, "food_mask", return_value=food),
            patch.object(detection, "_cluster_food", return_value=labels),
        ):
            regions = FoodDetector()._detect_segments(prepared, plate)

        self.assertEqual(len(regions), 2)
        self.assertEqual({region.area_px > 1000 for region in regions}, {False, True})
        self.assertFalse(np.any(regions[0].mask & regions[1].mask))

    def test_detector_prioritizes_yolo_and_adds_uncovered_segments(self):
        shape = (100, 100)
        first_mask = np.zeros(shape, dtype=bool)
        first_mask[20:40, 20:40] = True
        second_mask = np.zeros(shape, dtype=bool)
        second_mask[60:75, 60:75] = True
        segmented = [
            Detection((20, 20, 20, 20), "brown_dish", 0.6, first_mask, 400),
            Detection((60, 60, 15, 15), "vegetable_green", 0.5, second_mask, 225),
        ]
        yolo = [
            Detection((19, 19, 22, 22), "pizza", 0.8, area_px=484),
            Detection((82, 5, 12, 12), "apple", 0.7, area_px=144),
        ]
        detector = FoodDetector()
        detector._model = object()

        with (
            patch.object(detector, "_detect_segments", return_value=segmented) as segment,
            patch.object(detector, "_detect_yolo", return_value=yolo),
        ):
            results = detector.detect(None, None)

        segment.assert_called_once()
        self.assertEqual(len(results), 3)
        self.assertEqual(sum(item.label == "pizza" for item in results), 1)
        self.assertTrue(any(item.label == "apple" for item in results))
        self.assertTrue(any(item.label == "vegetable_green" for item in results))

    def test_tableware_is_not_treated_as_a_food_class(self):
        self.assertFalse({"bowl", "cup", "wine glass"} & detection._FOOD_COCO_CLASSES)

    def test_single_class_food_boxes_are_opt_in(self):
        box = SimpleNamespace(cls=np.array([0]), xyxy=np.array([[3, 4, 31, 36]]), conf=np.array([0.7]))
        result = SimpleNamespace(names={0: "item"}, boxes=[box])
        image = SimpleNamespace(image=np.zeros((40, 40, 3), dtype=np.uint8))
        calls = []

        def predict(*args, **kwargs):
            calls.append(kwargs)
            return [result]

        model = SimpleNamespace(predict=predict)
        generic = FoodDetector(food_region=False)
        dedicated = FoodDetector(food_region=True)
        generic._model = dedicated._model = model

        self.assertEqual(generic._detect_yolo(image), [])
        self.assertEqual([detection.label for detection in dedicated._detect_yolo(image)], ["food"])
        self.assertEqual(calls[-1]["conf"], 0.25)
        self.assertEqual(calls[-1]["iou"], 0.5)


if __name__ == "__main__":
    unittest.main()
