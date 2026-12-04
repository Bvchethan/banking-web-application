
pipeline {

    agent any

    tools {
        maven 'Maven-3.10.2'
        nodejs 'NodeJS-22'
    }

    options {
        skipDefaultCheckout(true)
        timestamps()
        disableConcurrentBuilds()
    }

    stages {

        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Backend Build and Test') {
            steps {
                dir('backend') {
                    sh 'mvn -B clean test'
                }
            }
        }

        stage('Frontend Build') {
            steps {
                dir('frontend') {
                    sh 'npm ci'
                    sh 'npm run build'
                }
            }
        }

        stage('Build Docker Images') {
            steps {
                sh '''
                    docker build \
                      -t banking-backend:${BUILD_NUMBER} \
                      -t banking-backend:latest \
                      -f backend/Dockerfile backend

                    docker build \
                      -t banking-frontend:${BUILD_NUMBER} \
                      -t banking-frontend:latest \
                      -f frontend/Dockerfile frontend
                '''
            }
        }

        stage('Push Docker Images') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'dockerhub-credentials',
                    usernameVariable: 'DOCKERHUB_USER',
                    passwordVariable: 'DOCKERHUB_TOKEN'
                )]) {
                    sh '''
                        echo "$DOCKERHUB_TOKEN" | docker login \
                          -u "$DOCKERHUB_USER" --password-stdin

                        docker tag banking-backend:${BUILD_NUMBER} \
                          $DOCKERHUB_USER/banking-backend:${BUILD_NUMBER}

                        docker tag banking-backend:${BUILD_NUMBER} \
                          $DOCKERHUB_USER/banking-backend:latest

                        docker tag banking-frontend:${BUILD_NUMBER} \
                          $DOCKERHUB_USER/banking-frontend:${BUILD_NUMBER}

                        docker tag banking-frontend:${BUILD_NUMBER} \
                          $DOCKERHUB_USER/banking-frontend:latest

                        docker push $DOCKERHUB_USER/banking-backend:${BUILD_NUMBER}
                        docker push $DOCKERHUB_USER/banking-backend:latest

                        docker push $DOCKERHUB_USER/banking-frontend:${BUILD_NUMBER}
                        docker push $DOCKERHUB_USER/banking-frontend:latest

                        docker logout
                    '''
                }
            }
        }
    }

    post {
        success {
            echo 'Banking application build, tests and Docker Hub push completed!'
        }
        failure {
            echo 'Pipeline failed. Check the console output.'
        }
    }
}
