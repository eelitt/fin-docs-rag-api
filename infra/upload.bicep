// Keep the private stack until the retirement procedure in docs/03-architecture.md is approved.
// Retail USD, Sweden Central, Azure Retail Prices API on 2026-12-03:
// Basic search is about $74 a month ($0.101 an hour) while the service exists.
// Postgres Standard_B1ms is $0.0199 an hour (about $15 a month) plus 32 GB at $0.1369 a GB-month (about $4).
// Service Bus Basic is $0.05 per million operations and has no monthly base fee.
// psql-fin-docs-rag already exists. The database and app environment must have private connectivity.
// When containerImage is set, this file points ca-fin-docs-rag at Basic search, Postgres, and Service Bus.
// This file does not create an Entra tenant, a sign-up flow, a redirect URL, or SMS.
// It is not deployed by infra/main.bicep. Do not deploy it until the human asks.

targetScope = 'resourceGroup'

param location string = 'swedencentral'
param foundryName string = 'rg-fin-docs-rag-resource'
param storageName string = 'stfindocsrag'
param shelfContainerName string = 'documents'
param uploadsContainerName string = 'uploads'
param environmentName string = 'cae-fin-docs-rag'
param appInsightsName string = 'appi-fin-docs-rag'
param webIdentityName string = 'id-fin-docs-rag-web'
param workerIdentityName string = 'id-fin-docs-rag-worker'
param workerAppName string = 'ca-fin-docs-rag-worker'
param webAppName string = 'ca-fin-docs-rag'
param searchName string = 'srch-fin-docs-rag-basic'
param postgresName string = 'psql-fin-docs-rag'
param postgresWebLogin string = 'fin_docs_web'
param postgresWorkerLogin string = 'fin_docs_worker'
@secure()
param postgresWebPassword string
@secure()
param postgresWorkerPassword string
param serviceBusName string = 'sb-fin-docs-rag'
param queueName string = 'jobs'
param containerImage string = ''
param chatDeploymentName string = 'gpt-4.1-mini'
param embeddingDeploymentName string = 'text-embedding-3-small'
param entraClientId string = ''
param entraAuthority string = ''
param entraApiAudience string = ''
param entraApiScope string = ''

var blobContributorRole = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
var postgresSslRootCert = '/app/.venv/lib/python3.12/site-packages/certifi/cacert.pem'
var searchReaderRole = '1407120a-92aa-4202-b7e9-c0e197c71c8f'
var searchContributorRole = '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
var openAiUserRole = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
var serviceBusSenderRole = '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
var serviceBusReceiverRole = '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'

resource foundry 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: foundryName
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageName
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' existing = {
  parent: storage
  name: 'default'
}

resource uploads 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: uploadsContainerName
  properties: {
    publicAccess: 'None'
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' existing = {
  name: environmentName
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}

resource webIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: webIdentityName
}

resource search 'Microsoft.Search/searchServices@2024-06-01-preview' = {
  name: searchName
  location: location
  sku: {
    name: 'basic'
  }
  properties: {
    replicaCount: 1
    partitionCount: 1
    publicNetworkAccess: 'enabled'
    disableLocalAuth: false
    semanticSearch: 'disabled'
    authOptions: {
      aadOrApiKey: {
        aadAuthFailureMode: 'http401WithBearerChallenge'
      }
    }
  }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' existing = {
  name: postgresName
}

resource postgresDatabase 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgres
  name: 'fin_docs_rag'
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

resource serviceBus 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: serviceBusName
  location: location
  sku: {
    name: 'Basic'
    tier: 'Basic'
  }
  properties: {
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: false
  }
}

resource queue 'Microsoft.ServiceBus/namespaces/queues@2022-10-01-preview' = {
  parent: serviceBus
  name: queueName
  properties: {
    maxDeliveryCount: 10
  }
}

resource workerIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: workerIdentityName
  location: location
}

resource workerUploadsContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(uploads.id, workerIdentity.id, blobContributorRole)
  scope: uploads
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', blobContributorRole)
    principalId: workerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource workerSearchContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, workerIdentity.id, searchContributorRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchContributorRole)
    principalId: workerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource workerOpenAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, workerIdentity.id, openAiUserRole)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', openAiUserRole)
    principalId: workerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource workerServiceBusReceiver 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(serviceBus.id, workerIdentity.id, serviceBusReceiverRole)
  scope: serviceBus
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', serviceBusReceiverRole)
    principalId: workerIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource webSearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, webIdentity.id, searchReaderRole)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', searchReaderRole)
    principalId: webIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource webServiceBusSender 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(serviceBus.id, webIdentity.id, serviceBusSenderRole)
  scope: serviceBus
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', serviceBusSenderRole)
    principalId: webIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource webUploadsContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(uploads.id, webIdentity.id, blobContributorRole)
  scope: uploads
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', blobContributorRole)
    principalId: webIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource worker 'Microsoft.App/containerApps@2024-10-02-preview' = if (containerImage != '') {
  name: workerAppName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${workerIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      secrets: [
        {
          name: 'app-insights'
          value: appInsights.properties.ConnectionString
        }
        {
          name: 'postgres-password'
          value: postgresWorkerPassword
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'worker'
          image: containerImage
          command: [
            'python'
          ]
          args: [
            '-m'
            'fin_docs_rag.worker_process'
          ]
          env: [
            { name: 'AZURE_CLIENT_ID', value: workerIdentity.properties.clientId }
            { name: 'AZURE_OPENAI_ENDPOINT', value: 'https://${foundryName}.openai.azure.com/' }
            { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: chatDeploymentName }
            { name: 'AZURE_OPENAI_EMBEDDING_DEPLOYMENT', value: embeddingDeploymentName }
            { name: 'AZURE_SEARCH_ENDPOINT', value: 'https://${searchName}.search.windows.net' }
            { name: 'AZURE_STORAGE_ACCOUNT', value: storageName }
            { name: 'AZURE_STORAGE_CONTAINER', value: shelfContainerName }
            { name: 'AZURE_STORAGE_UPLOADS_CONTAINER', value: uploadsContainerName }
            { name: 'AZURE_SERVICEBUS_NAMESPACE', value: serviceBusName }
            { name: 'AZURE_SERVICEBUS_QUEUE', value: queueName }
            { name: 'POSTGRES_HOST', value: postgres.properties.fullyQualifiedDomainName }
            { name: 'POSTGRES_DATABASE', value: postgresDatabase.name }
            { name: 'POSTGRES_USER', value: postgresWorkerLogin }
            { name: 'POSTGRES_PASSWORD', secretRef: 'postgres-password' }
            { name: 'POSTGRES_SSLROOTCERT', value: postgresSslRootCert }
            { name: 'OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT', value: 'false' }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'app-insights' }
          ]
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
        rules: [
          {
            name: 'jobs'
            custom: {
              type: 'azure-servicebus'
              identity: workerIdentity.id
              metadata: {
                queueName: queue.name
                namespace: serviceBus.name
                messageCount: '1'
              }
            }
          }
        ]
      }
    }
  }
  dependsOn: [
    workerUploadsContributor
    workerSearchContributor
    workerOpenAiUser
    workerServiceBusReceiver
  ]
}

resource web 'Microsoft.App/containerApps@2024-03-01' = if (containerImage != '') {
  name: webAppName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${webIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      secrets: [
        {
          name: 'app-insights'
          value: appInsights.properties.ConnectionString
        }
        {
          name: 'postgres-password'
          value: postgresWebPassword
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: containerImage
          env: [
            { name: 'AZURE_CLIENT_ID', value: webIdentity.properties.clientId }
            { name: 'AZURE_OPENAI_ENDPOINT', value: 'https://${foundryName}.openai.azure.com/' }
            { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: chatDeploymentName }
            { name: 'AZURE_OPENAI_EMBEDDING_DEPLOYMENT', value: embeddingDeploymentName }
            { name: 'AZURE_SEARCH_ENDPOINT', value: 'https://${searchName}.search.windows.net' }
            { name: 'AZURE_STORAGE_ACCOUNT', value: storageName }
            { name: 'AZURE_STORAGE_CONTAINER', value: shelfContainerName }
            { name: 'AZURE_STORAGE_UPLOADS_CONTAINER', value: uploadsContainerName }
            { name: 'AZURE_SERVICEBUS_NAMESPACE', value: serviceBusName }
            { name: 'AZURE_SERVICEBUS_QUEUE', value: queueName }
            { name: 'POSTGRES_HOST', value: postgres.properties.fullyQualifiedDomainName }
            { name: 'POSTGRES_DATABASE', value: postgresDatabase.name }
            { name: 'POSTGRES_USER', value: postgresWebLogin }
            { name: 'POSTGRES_PASSWORD', secretRef: 'postgres-password' }
            { name: 'POSTGRES_SSLROOTCERT', value: postgresSslRootCert }
            { name: 'TRUST_AZURE_INGRESS', value: '1' }
            { name: 'ENTRA_CLIENT_ID', value: entraClientId }
            { name: 'ENTRA_AUTHORITY', value: entraAuthority }
            { name: 'ENTRA_API_AUDIENCE', value: entraApiAudience }
            { name: 'ENTRA_API_SCOPE', value: entraApiScope }
            { name: 'OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT', value: 'false' }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'app-insights' }
          ]
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          probes: [
            {
              type: 'Liveness'
              httpGet: {
                path: '/health'
                port: 8000
                scheme: 'HTTP'
              }
              initialDelaySeconds: 10
              periodSeconds: 30
              failureThreshold: 3
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/ready/public'
                port: 8000
                scheme: 'HTTP'
              }
              initialDelaySeconds: 10
              periodSeconds: 30
              failureThreshold: 3
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
    }
  }
  dependsOn: [
    webSearchReader
    webServiceBusSender
    webUploadsContributor
  ]
}

output basicSearchName string = search.name
output postgresName string = postgres.name
output serviceBusName string = serviceBus.name
output workerAppName string = containerImage == '' ? '' : worker.name
