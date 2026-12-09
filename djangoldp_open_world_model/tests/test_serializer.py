from django.conf import settings
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from djangoldp_open_world_model.serializers import OpenWorldLDPSerializer
from djangoldp_open_world_model.tests.models import Organization


class OpenWorldLDPSerializerTestCase(TestCase):
    def _get_serializer_class(self, model, depth, fields):
        try:
            serializer_class = model.serializer_class()
        except AttributeError:
            serializer_class = OpenWorldLDPSerializer

        # NOTE: LDPSerializer cannot be used without meta args:
        #   https://git.startinblox.com/djangoldp-packages/djangoldp/-/issues/277
        meta_args = {
            "model": model,
            "depth": depth,
            "fields": fields,
        }
        meta_class = type("Meta", (), meta_args)
        return type(serializer_class)(
            serializer_class.__class__.__name__,
            (serializer_class,),
            {"Meta": meta_class},
        )

    def test_additional_field_serialization(self):
        # Pass a serializer data which is not known to the model.
        org = Organization.objects.create(name="job test")
        post = {
            "@id": f"{settings.BASE_URL}/organizations/{org.pk}/",
            "name": "Organization Name",
            "someUnknownField": "Additional data, unknown to the model definition",
        }
        serializer_class = self._get_serializer_class(
            Organization, 1, ("@id", "name", "additional")
        )
        serializer = serializer_class(data=post, instance=org)
        serializer.is_valid(raise_exception=True)
        result = serializer.save()

        # The unknown field should be stored on the saved instance.
        self.assertEqual(result.name, post["name"])
        self.assertEqual(
            result.additional, {"someUnknownField": post["someUnknownField"]}
        )

    def test_post_closed_shacl_file(self):
        test_shacl = """
        @prefix ex: <http://localhost:8000/> .
        @prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
        @prefix sh:   <http://www.w3.org/ns/shacl#> .

        ex:ClosedShapeExampleShape
            a sh:NodeShape ;
            sh:targetNode ex:Alice, ex:Bob ;
            sh:closed true ;
            sh:ignoredProperties (rdf:type) ;
            sh:property [
                sh:path ex:firstName ;
            ] ;
            sh:property [
                sh:path ex:lastName ;
            ] .
        """

        """
        Below JSON-LD is equivalent to turtle:

        @prefix ex: <http://localhost:8000/> .

        ex:Alice
            ex:firstName "Alice" .

        ex:Bob
            ex:firstName "Bob" ;
            ex:middleInitial "J" .
        """
        data = [
            {
                "@id": "http://localhost:8000/Alice",
                "http://localhost:8000/firstName": [{"@value": "Alice"}],
            },
            {
                "@id": "http://localhost:8000/Bob",
                "http://localhost:8000/firstName": [{"@value": "Bob"}],
                "http://localhost:8000/middleInitial": [{"@value": "J"}],
            },
        ]

        serializer_class = self._get_serializer_class(
            Organization, 1, ("@id", "name", "additional")
        )
        serializer_class._shacl_document = test_shacl
        serializer = serializer_class(data=data)
        with self.assertRaises(ValidationError):
            serializer.is_valid(raise_exception=True)

        self.assertEqual(len(serializer.errors["error"]), 1)
        err_msg = serializer.errors["error"][0]
        self.assertEqual(err_msg.code, "invalid")
        self.assertIn(
            'Node <http://localhost:8000/Bob> is closed. It cannot have value: Literal("J")',
            str(err_msg),
        )
