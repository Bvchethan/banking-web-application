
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

        stage('Deployment Check Tests') {
            steps {
                sh 'node --test scripts/verify-deployment.test.cjs'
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

        stage('Deploy') {
            steps {
                withCredentials([
                    string(credentialsId: 'mysql-root-password',
                           variable: 'MYSQL_ROOT_PASSWORD'),
                    string(credentialsId: 'db-password',
                           variable: 'DB_PASSWORD'),
                    string(credentialsId: 'jwt-secret',
                           variable: 'JWT_SECRET')
                ]) {
                    withEnv([
                        "IMAGE_TAG=${BUILD_NUMBER}",
                        "DB_NAME=banking_app",
                        "DB_USERNAME=banking_user"
                    ]) {
                        sh '''
                            echo "Deploying build ${IMAGE_TAG}"

                            docker compose -p bankingwebapplication \
                              pull backend frontend

                            docker compose -p bankingwebapplication \
                              up -d --no-build --no-deps backend frontend

                            docker compose -p bankingwebapplication ps
                        '''
                    }
                }
            }
        }

        stage('Verify Deployment') {
            steps {
                timeout(time: 4, unit: 'MINUTES') {
                    sh 'node scripts/verify-deployment.cjs --image-tag "$BUILD_NUMBER"'
                }
            }
        }
    }

    post {
        success {
            echo 'Banking application build, tests, Docker Hub push, deployment and health checks completed!'
        }
        failure {
            echo 'Pipeline failed. Check the console output.'
        }
    }
}
