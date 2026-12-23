<#macro endpoint_macro docsUrl="">
{

  <@lib.endpointInfo
      id = "getProcessDefinitionBpmn20XmlByKeyAndTenantId"
      tag = "Process Definition"
      summary = "Get XML"
      desc = "Retrieves the BPMN 2.0 XML of the latest version of a process definition for a tenant.
              See the [BPMN 2.0 Reference](${docsUrl}/reference/bpmn20/) for the elements
              the engine executes and their Operaton extensions." />

  "parameters" : [

    <@lib.parameter
        name = "key"
        location = "path"
        type = "string"
        required = true
        desc = "The key of the process definition (the latest version thereof) whose XML should be retrieved."/>

    <@lib.parameter
        name = "tenant-id"
        location = "path"
        type = "string"
        required = true
        last = true
        desc = "The id of the tenant the process definition belongs to."/>
  ],

  "responses" : {

    <@lib.response
        code = "200"
        dto = "ProcessDefinitionDiagramDto"
        desc = "Request successful."
        examples = ['"example-1": {
                     "summary": "GET `/process-definition/key/aProcessDefinitionKey/tenant-id/aTenantId/xml`",
                     "value": {
                       "id": "anProcessDefinitionId",
                       "bpmn20Xml": "<?xml version=\\"1.0\\" encoding=\\"UTF-8\\"?>\n<definitions
                         xmlns=\\"http://www.omg.org/spec/BPMN/20100524/MODEL\\"
                         xmlns:operaton=\\"http://operaton.org/schema/1.0/bpmn\\"
                         targetNamespace=\\"Examples\\">
                         <process id=\\"oneTaskProcess\\" isExecutable=\\"true\\">
                           <startEvent id=\\"theStart\\" />
                           <sequenceFlow id=\\"flow1\\" sourceRef=\\"theStart\\" targetRef=\\"theEnd\\" />
                           <endEvent id=\\"theEnd\\" />
                         </process>
                       </definitions>"
                     }
                   }'
                 ] />
    <@lib.response
        code = "403"
        dto = "AuthorizationExceptionDto"
        desc = "The Process Definition xml cannot be retrieved due to missing permissions on the Process Definition resource.
                See the [Introduction](${docsUrl}/reference/rest/overview/#error-handling)
                for the error response format." />
    <@lib.response
        code = "404"
        dto = "ExceptionDto"
        desc = "Process definition with given id does not exist. See the
                [Introduction](${docsUrl}/reference/rest/overview/#error-handling)
                for the error response format." />

    <@lib.errorResponses docsUrl=docsUrl last = true />

  }
}

</#macro>