import json

from djangoldp.serializers.model_serializer import LDPSerializer
from pyshacl import validate
from rdflib import Graph
from rest_framework.exceptions import ValidationError


class OpenWorldLDPSerializer(LDPSerializer):
    store_jsonld_terms = False
    _shacl_document = None

    def serialize_additional_fields(self, obj, data):
        """
        Serializes additional fields, not configured on the model. By default leverages the "additional" field on Model.
        :param obj: the instance serialized.
        :param data: the serialized data
            NOTE that at this time it will contain serialized data, from to_representation
        """
        if getattr(obj, "additional", None) is not None:
            for key in obj.additional:
                if key in data:
                    continue  # The "additional" field is not a means of overriding values.
                data[key] = obj.additional[key]
        if "additional" in data:
            data.pop("additional")
        return data

    def to_internal_value_pre_process_data(self, data):
        super().to_internal_value_pre_process_data(data)

        # the OpenWorldModel field "additional", which is used for storing/serializing unforeseen fields.
        additional_fields = set(data.keys()).difference({*self.fields})
        if not self.store_jsonld_terms:
            # NOTE: the assumption is made that only JSON-LD is using "@".
            additional_fields = {f for f in additional_fields if not f.startswith("@")}
        data["additional"] = {k: data[k] for k in additional_fields}

    def get_shacl_graph(self):
        if self._shacl_document is None:
            return None
        graph = Graph()
        graph.parse(data=self._shacl_document, format="ttl")
        return graph

    def get_ont_graph(self):
        """
        ont_graph is an rdflib Graph object or file path or Web URL.
        A graph containing extra ontological information, or None if not required.
        This method is left blank as a hook for a serializer which needs it.
        """

    def perform_shacl_validation(self):
        """
        :raises ValidationError: if the serializer data doesn't conform to the SHACL document.
        """
        shacl_graph = self.get_shacl_graph()
        if shacl_graph is None:
            return

        graph = Graph()
        graph.parse(data=json.dumps(self.initial_data), format="json-ld")
        conforms, _results_graph, results_text = validate(
            graph, shacl_graph=shacl_graph, ont_graph=self.get_ont_graph()
        )
        if not conforms:
            raise ValidationError(results_text)

    def is_valid(self, *, raise_exception=False):
        """
        Extended from DjangoLDP / Django Rest Framework,
        to apply SHACL restrictions to the data incoming.
        """
        assert hasattr(self, "initial_data"), (
            "Cannot call `.is_valid()` as no `data=` keyword argument was "
            "passed when instantiating the serializer instance."
        )

        if not hasattr(self, "_validated_data"):
            try:
                self.perform_shacl_validation()
            except ValidationError as exc:
                self._validated_data = {}
                self._errors = {"error": exc.detail}
            else:
                self._errors = {}

        return super().is_valid(raise_exception=raise_exception)
